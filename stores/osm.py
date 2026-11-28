"""Load shops from OpenStreetMap (Overpass API) for an area, on demand.

Stores are no longer limited to a fixed Cairo snapshot: when a user's zone is
not covered by a recent sync, the shops inside it are fetched from Overpass and
upserted by their OSM id. Each synced circle is remembered (SyncedArea) for
SYNC_TTL so the free, volunteer-run Overpass servers are queried rarely.
"""
import json
import logging
import random
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.contrib.gis.db.models.functions import Distance
from django.contrib.gis.geos import Point
from django.db import IntegrityError, connection, transaction
from django.utils import timezone

from .models import Inventory, Store, SyncedArea

logger = logging.getLogger(__name__)

# Public Overpass instances, tried in order. They are often slow or busy.
OVERPASS_URLS = [
    'https://overpass-api.de/api/interpreter',
    'https://maps.mail.ru/osm/tools/overpass/api/interpreter',
    'https://overpass.private.coffee/api/interpreter',
]
USER_AGENT = 'Kartpool/1.0 (community delivery app)'
REQUEST_TIMEOUT_S = 60
SYNC_TTL = timedelta(days=7)
FAILURE_BACKOFF_S = 300
MAX_SYNC_RADIUS_M = 12_000
# Sync a bit more than the zone, so small zone moves don't trigger new queries.
SYNC_MARGIN_M = 2_000

SHOP_TYPES = [
    'supermarket', 'convenience', 'grocery', 'general', 'kiosk', 'deli',
    'greengrocer', 'bakery', 'butcher', 'chemist',
]

# OSM has no product data, so new stores get a starter inventory by shop type.
# Admins can edit it afterwards; items are shared rows in the Inventory table.
CATALOG = {
    'general': [
        ('Fresh Milk', '25.00'), ('Baladi Bread', '5.00'), ('Feta Cheese', '45.00'),
        ('Mineral Water (1.5L)', '7.00'), ('Cola Can', '15.00'), ('Red Eggs (Pack of 10)', '55.00'),
        ('Dark Chocolate', '35.00'), ('Chips', '10.00'), ('Yogurt', '8.00'), ('Rice (1kg)', '30.00'),
        ('Sugar (1kg)', '35.00'), ('Pasta (400g)', '18.00'), ('Cooking Oil (1L)', '75.00'), ('Tea (40 bags)', '40.00'),
    ],
    'bakery': [
        ('Baladi Bread', '5.00'), ('Fino Bread', '3.00'), ('Croissant', '15.00'), ('Cake Slice', '30.00'),
    ],
    'greengrocer': [
        ('Tomatoes (1kg)', '20.00'), ('Potatoes (1kg)', '18.00'), ('Onions (1kg)', '15.00'),
        ('Bananas (1kg)', '35.00'), ('Oranges (1kg)', '25.00'),
    ],
    'butcher': [
        ('Beef (1kg)', '420.00'), ('Whole Chicken', '180.00'), ('Minced Meat (1kg)', '400.00'),
    ],
    'pharmacy': [
        ('Paracetamol (20 tabs)', '30.00'), ('Face Masks (10 pack)', '25.00'),
        ('Hand Sanitizer', '40.00'), ('Vitamin C (20 tabs)', '60.00'),
    ],
}
CATALOG_FOR_TYPE = {
    'bakery': 'bakery', 'greengrocer': 'greengrocer', 'butcher': 'butcher',
    'pharmacy': 'pharmacy', 'chemist': 'pharmacy',
}

_failures = {}
_in_progress = set()
_failures_lock = threading.Lock()


class OverpassError(Exception):
    pass


def _area_key(center, radius_m):
    return (round(center.y, 2), round(center.x, 2), radius_m // 1000)


def is_area_covered(center, radius_m):
    """True if a recent sync covered the whole circle (center, radius_m)."""
    fresh = SyncedArea.objects.filter(synced_at__gte=timezone.now() - SYNC_TTL).annotate(
        dist=Distance('center', center))
    return any(a.dist.m + radius_m <= a.radius_m for a in fresh)


def build_query(lat, lng, radius_m):
    shops = '|'.join(SHOP_TYPES)
    around = f'(around:{int(radius_m)},{lat:.6f},{lng:.6f})'
    return (
        '[out:json][timeout:25];('
        f'nwr["shop"~"^({shops})$"]["name"]{around};'
        f'nwr["amenity"="pharmacy"]["name"]{around};'
        ');out center tags;'
    )


def query_overpass(lat, lng, radius_m):
    body = urllib.parse.urlencode({'data': build_query(lat, lng, radius_m)}).encode()
    last_error = None
    for url in OVERPASS_URLS:
        req = urllib.request.Request(url, data=body, headers={'User-Agent': USER_AGENT})
        try:
            with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT_S) as resp:
                return json.load(resp).get('elements', [])
        except (urllib.error.URLError, TimeoutError, ValueError) as exc:
            last_error = exc
            logger.warning('Overpass request to %s failed: %s', url, exc)
    raise OverpassError(str(last_error))


def parse_element(el):
    """Turn an Overpass element into Store field values, or None if unusable."""
    tags = el.get('tags') or {}
    name = (tags.get('name') or tags.get('name:en') or '').strip()
    if el.get('type') == 'node':
        lat, lng = el.get('lat'), el.get('lon')
    else:
        center = el.get('center') or {}
        lat, lng = center.get('lat'), center.get('lon')
    if not name or lat is None or lng is None:
        return None

    store_type = tags.get('shop') or ('pharmacy' if tags.get('amenity') == 'pharmacy' else 'shop')
    street = ' '.join(filter(None, [tags.get('addr:housenumber'), tags.get('addr:street')]))
    address = ', '.join(filter(None, [street, tags.get('addr:suburb'), tags.get('addr:city')]))
    return {
        'osm_type': el['type'],
        'osm_id': el['id'],
        'name': name[:100],
        'store_type': store_type[:50],
        'address': address[:255],
        'city': (tags.get('addr:city') or '')[:50],
        'phone': (tags.get('phone') or tags.get('contact:phone') or '')[:100] or None,
        'opening_hours': (tags.get('opening_hours') or '')[:255],
        'latitude': lat,
        'longitude': lng,
        'location': Point(lng, lat, srid=4326),
    }


def _catalog_items():
    items = {}
    for key, entries in CATALOG.items():
        items[key] = [
            Inventory.objects.get_or_create(item_name=name, defaults={'price': Decimal(price)})[0]
            for name, price in entries
        ]
    return items


def _starter_inventory(store, catalog):
    items = catalog[CATALOG_FOR_TYPE.get(store.store_type, 'general')]
    # Deterministic per store, so a re-sync never reshuffles its items.
    rng = random.Random(store.osm_id)
    return rng.sample(items, k=max(1, min(len(items), rng.randint(len(items) // 2 + 1, len(items)))))


@transaction.atomic
def upsert_stores(parsed):
    """Create new stores and refresh existing ones. Returns (created, updated)."""
    keys = {(p['osm_type'], p['osm_id']) for p in parsed}
    existing = {
        (s.osm_type, s.osm_id): s
        for s in Store.objects.filter(osm_id__in=[k[1] for k in keys])
        if (s.osm_type, s.osm_id) in keys
    }
    to_create, to_update = [], []
    for values in parsed:
        store = existing.get((values['osm_type'], values['osm_id']))
        if store is None:
            to_create.append(Store(**values))
        else:
            for field, value in values.items():
                setattr(store, field, value)
            to_update.append(store)

    if to_update:
        Store.objects.bulk_update(to_update, [
            'name', 'store_type', 'address', 'city', 'phone', 'opening_hours',
            'latitude', 'longitude', 'location',
        ], batch_size=500)

    if to_create:
        created = Store.objects.bulk_create(to_create, batch_size=500, ignore_conflicts=False)
        catalog = _catalog_items()
        Through = Store.inventory.through
        Through.objects.bulk_create([
            Through(store_id=store.id, inventory_id=item.id)
            for store in created for item in _starter_inventory(store, catalog)
        ], batch_size=1000, ignore_conflicts=True)
    return len(to_create), len(to_update)


def ensure_area_synced(lat, lng, radius_m, force=False):
    """Make sure shops around (lat, lng) are in the database.

    Returns a dict describing what happened; never raises for network problems,
    so store search keeps working (with the stores already known) when
    Overpass is down.
    """
    center = Point(lng, lat, srid=4326)
    radius_m = int(min(radius_m + SYNC_MARGIN_M, MAX_SYNC_RADIUS_M))

    if not force and is_area_covered(center, radius_m - SYNC_MARGIN_M):
        return {'synced': False, 'reason': 'cached'}

    key = _area_key(center, radius_m)
    with _failures_lock:
        failed_at = _failures.get(key)
    if not force and failed_at and time.monotonic() - failed_at < FAILURE_BACKOFF_S:
        return {'synced': False, 'reason': 'backoff'}

    try:
        elements = query_overpass(lat, lng, radius_m)
    except OverpassError:
        with _failures_lock:
            _failures[key] = time.monotonic()
        return {'synced': False, 'reason': 'error'}

    parsed = [p for p in (parse_element(el) for el in elements) if p]
    try:
        created, updated = upsert_stores(parsed)
    except IntegrityError:
        # Another worker synced the same shops at the same moment; theirs wins.
        logger.info('Concurrent OSM sync detected, skipping')
        return {'synced': False, 'reason': 'concurrent'}

    SyncedArea.objects.create(center=center, radius_m=radius_m, store_count=len(parsed))
    logger.info('OSM sync %.4f,%.4f r=%dm: %d new, %d updated', lat, lng, radius_m, created, updated)
    return {'synced': True, 'created': created, 'updated': updated}


def _sync_in_background(key, lat, lng, radius_m):
    try:
        ensure_area_synced(lat, lng, radius_m)
    except Exception:  # never let a background thread die silently
        logger.exception('Background OSM sync failed')
    finally:
        with _failures_lock:
            _in_progress.discard(key)
        connection.close()  # threads get their own DB connection; release it


def request_area_sync(lat, lng, radius_m):
    """Non-blocking version for web requests.

    Returns "cached" (area already loaded), "syncing" (an import is running;
    ask again in a few seconds), or "backoff" (Overpass failed recently).
    Overpass can take 30s+ to answer, so web requests never wait for it.
    """
    if not getattr(settings, 'OSM_SYNC_ASYNC', True):
        result = ensure_area_synced(lat, lng, radius_m)
        return 'synced' if result.get('synced') else result.get('reason')

    center = Point(lng, lat, srid=4326)
    full_radius = int(min(radius_m + SYNC_MARGIN_M, MAX_SYNC_RADIUS_M))
    if is_area_covered(center, radius_m):
        return 'cached'
    key = _area_key(center, full_radius)
    with _failures_lock:
        if key in _in_progress:
            return 'syncing'
        failed_at = _failures.get(key)
        if failed_at and time.monotonic() - failed_at < FAILURE_BACKOFF_S:
            return 'backoff'
        _in_progress.add(key)
    threading.Thread(target=_sync_in_background, args=(key, lat, lng, radius_m),
                     name='osm-sync', daemon=True).start()
    return 'syncing'
