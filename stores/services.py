from django.contrib.gis.db.models.functions import Distance
from django.contrib.gis.measure import D
from django.db.models import Q

from .models import Store
from .osm import request_area_sync
from .serializers import NearbyStoreSerializer

DEFAULT_RADIUS_KM = 5
MAX_RADIUS_KM = 10
MAX_RESULTS = 100


def clamp_radius(radius_km):
    try:
        radius_km = float(radius_km)
    except (TypeError, ValueError):
        return DEFAULT_RADIUS_KM
    return min(max(radius_km, 0.5), MAX_RADIUS_KM)


def get_nearby_stores(center, radius_km=DEFAULT_RADIUS_KM, sync=True):
    """Stores inside the circle, nearest first, plus the OpenStreetMap import
    state for the area ("cached", "syncing", "backoff", ...)."""
    sync_result = None
    if sync:
        sync_result = request_area_sync(center.y, center.x, radius_km * 1000)
    stores = (
        Store.objects
        .filter(location__distance_lte=(center, D(km=radius_km)))
        .annotate(distance=Distance('location', center))
        .order_by('distance')[:MAX_RESULTS]
    )
    return NearbyStoreSerializer(stores, many=True).data, sync_result


def get_searched_stores(q, center, radius_km=None):
    """Search by name, address or type, nearest first. Searches inside the zone
    when a radius is given, otherwise all known stores."""
    stores = Store.objects.all()
    if q:
        stores = stores.filter(
            Q(name__icontains=q) | Q(address__icontains=q) | Q(store_type__icontains=q)
        )
    if radius_km:
        stores = stores.filter(location__distance_lte=(center, D(km=radius_km)))
    stores = stores.annotate(distance=Distance('location', center)).order_by('distance')[:50]
    return NearbyStoreSerializer(stores, many=True).data
