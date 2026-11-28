from unittest import mock

from django.contrib.gis.geos import Point
from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.models import CustomUser

from . import osm
from .models import Store, SyncedArea

ELEMENTS = [
    {'type': 'node', 'id': 1, 'lat': 30.0444, 'lon': 31.2357,
     'tags': {'shop': 'supermarket', 'name': 'Corner Market', 'addr:street': 'Tahrir St', 'opening_hours': 'Mo-Su 08:00-23:00'}},
    {'type': 'way', 'id': 2, 'center': {'lat': 30.0450, 'lon': 31.2360},
     'tags': {'shop': 'bakery', 'name': 'Good Bread'}},
    {'type': 'node', 'id': 3, 'lat': 30.0451, 'lon': 31.2361, 'tags': {'shop': 'kiosk'}},  # no name: skipped
    {'type': 'node', 'id': 4, 'lat': 30.0452, 'lon': 31.2362, 'tags': {'amenity': 'pharmacy', 'name': 'Pharma'}},
]


@override_settings(OSM_SYNC_ASYNC=False)
class OsmSyncTests(TestCase):
    def test_sync_imports_then_uses_cache(self):
        with mock.patch.object(osm, 'query_overpass', return_value=ELEMENTS) as q:
            result = osm.ensure_area_synced(30.0444, 31.2357, 3000)
            self.assertEqual(result, {'synced': True, 'created': 3, 'updated': 0})
            self.assertEqual(osm.ensure_area_synced(30.0445, 31.2358, 2000)['reason'], 'cached')
            self.assertEqual(q.call_count, 1)

        market = Store.objects.get(osm_id=1)
        self.assertEqual(market.opening_hours, 'Mo-Su 08:00-23:00')
        self.assertTrue(market.inventory.exists())
        bread = Store.objects.get(osm_type='way', osm_id=2)
        self.assertIn('Baladi Bread', [i.item_name for i in bread.inventory.all()])
        self.assertEqual(Store.objects.get(osm_id=4).store_type, 'pharmacy')

    def test_resync_updates_instead_of_duplicating(self):
        with mock.patch.object(osm, 'query_overpass', return_value=ELEMENTS):
            osm.ensure_area_synced(30.0444, 31.2357, 3000)
        renamed = [dict(ELEMENTS[0], tags={**ELEMENTS[0]['tags'], 'name': 'Corner Market 2'})]
        with mock.patch.object(osm, 'query_overpass', return_value=renamed):
            result = osm.ensure_area_synced(30.0444, 31.2357, 3000, force=True)
        self.assertEqual(result['updated'], 1)
        self.assertEqual(Store.objects.filter(osm_id=1).count(), 1)
        self.assertEqual(Store.objects.get(osm_id=1).name, 'Corner Market 2')

    def test_overpass_failure_is_not_fatal(self):
        with mock.patch.object(osm, 'query_overpass', side_effect=osm.OverpassError('down')):
            self.assertEqual(osm.ensure_area_synced(10.0, 10.0, 1000)['reason'], 'error')
        self.assertFalse(SyncedArea.objects.exists())

    def test_api_filters_by_radius(self):
        # Alexandria: away from the Cairo stores that older migrations insert.
        Store.objects.create(name='Near', location=Point(29.9200, 31.2010, srid=4326), latitude=31.201, longitude=29.92)
        Store.objects.create(name='Far', location=Point(30.0500, 31.3000, srid=4326), latitude=31.3, longitude=30.05)
        with mock.patch.object(osm, 'query_overpass', return_value=[]):
            data = self.client.get(reverse('nearby-stores'), {'lat': 31.2001, 'lng': 29.9187, 'radius_km': 3}).json()
        self.assertEqual([s['name'] for s in data['stores']], ['Near'])
        self.assertEqual(self.client.get(reverse('nearby-stores'), {'lat': 'x', 'lng': 1}).status_code, 400)


class ZoneTests(TestCase):
    def test_save_zone(self):
        user = CustomUser.objects.create_user('z', password='x')
        self.client.force_login(user)
        resp = self.client.post(reverse('save-zone'), {'lat': 30.05, 'lng': 31.24, 'radius_km': 5})
        self.assertEqual(resp.json()['zone'], {'lat': 30.05, 'lng': 31.24, 'radius_km': 5})
        self.assertEqual(self.client.post(reverse('save-zone'), {'lat': 30, 'lng': 31, 'radius_km': 7}).status_code, 400)
        self.assertEqual(self.client.get(reverse('save-zone')).status_code, 405)
