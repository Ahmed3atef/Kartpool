from django.contrib.gis.geos import Point
from django.test import TestCase
from django.urls import reverse

from accounts.models import CustomUser
from stores.models import Inventory, Store

from . import services
from .models import WishlistItem as Request

CAIRO = Point(31.2357, 30.0444, srid=4326)
NEAR = Point(31.2400, 30.0460, srid=4326)      # ~0.5 km away
FAR = Point(31.4000, 30.1500, srid=4326)       # ~20 km away


class LifecycleTests(TestCase):
    def setUp(self):
        self.alice = CustomUser.objects.create_user('alice', password='x', zone_center=CAIRO, zone_radius_km=3)
        self.bob = CustomUser.objects.create_user('bob', password='x', zone_center=NEAR, zone_radius_km=3)
        self.far = CustomUser.objects.create_user('far', password='x', zone_center=FAR, zone_radius_km=1)
        self.milk = Inventory.objects.create(item_name='Milk', price='25.00')
        self.store = Store.objects.create(name='Shop', city='Cairo', address='', location=NEAR,
                                          latitude=NEAR.y, longitude=NEAR.x)
        self.store.inventory.add(self.milk)

    def karma(self, user):
        user.refresh_from_db()
        return user.karma_points

    def post(self, karma=5):
        draft, _ = services.add_item(self.alice, self.store.id, self.milk.id)
        return services.post_request(self.alice, draft.id, karma)

    def test_new_users_get_welcome_karma(self):
        self.assertEqual(self.karma(self.alice), 20)

    def test_full_lifecycle_moves_karma_once(self):
        req = self.post(5)
        self.assertEqual(req.status, Request.OPEN)
        self.assertEqual(self.karma(self.alice), 15)          # held
        self.assertEqual(req.location, self.alice.zone_center)

        services.accept_request(self.bob, req.id)
        services.mark_delivered(self.bob, req.id)
        self.assertEqual(self.karma(self.bob), 20)            # not paid yet
        services.confirm_received(self.alice, req.id)
        self.assertEqual(self.karma(self.bob), 25)
        self.assertEqual(self.karma(self.alice), 15)
        with self.assertRaises(services.RequestError):
            services.confirm_received(self.alice, req.id)      # no double payment
        self.assertEqual(self.karma(self.bob), 25)

    def test_cancel_refunds(self):
        req = self.post(7)
        services.cancel_request(self.alice, req.id)
        self.assertEqual(self.karma(self.alice), 20)
        self.assertEqual(Request.objects.get(pk=req.id).status, Request.CANCELLED)

    def test_cannot_cancel_after_accept_or_offer_more_than_balance(self):
        req = self.post(5)
        services.accept_request(self.bob, req.id)
        with self.assertRaises(services.RequestError):
            services.cancel_request(self.alice, req.id)
        draft, _ = services.add_item(self.alice, self.store.id, self.milk.id)
        with self.assertRaises(services.RequestError):
            services.post_request(self.alice, draft.id, 999)
        self.assertEqual(self.karma(self.alice), 15)

    def test_zone_rules(self):
        req = self.post(5)
        self.assertIn(req, services.nearby_open_requests(self.bob))
        self.assertNotIn(req, services.nearby_open_requests(self.far))
        self.assertNotIn(req, services.nearby_open_requests(self.alice))   # own request
        with self.assertRaises(services.RequestError):
            services.accept_request(self.far, req.id)
        with self.assertRaises(services.RequestError):
            services.accept_request(self.alice, req.id)

    def test_only_one_helper_and_release(self):
        carol = CustomUser.objects.create_user('carol', password='x', zone_center=CAIRO, zone_radius_km=3)
        req = self.post(5)
        services.accept_request(self.bob, req.id)
        with self.assertRaises(services.RequestError):
            services.accept_request(carol, req.id)
        services.release_request(self.bob, req.id)
        services.accept_request(carol, req.id)
        self.assertEqual(Request.objects.get(pk=req.id).helper, carol)

    def test_posting_needs_zone_and_items_from_that_store(self):
        nozone = CustomUser.objects.create_user('nozone', password='x')
        draft, _ = services.add_item(nozone, self.store.id, self.milk.id)
        with self.assertRaises(services.RequestError):
            services.post_request(nozone, draft.id, 1)
        other = Inventory.objects.create(item_name='Not sold here', price='1.00')
        with self.assertRaises(services.RequestError):
            services.add_item(self.alice, self.store.id, other.id)

    def test_views_require_post_and_show_tabs(self):
        self.client.force_login(self.alice)
        req = self.post(5)
        self.assertEqual(self.client.get(reverse('request-cancel', args=[req.id])).status_code, 405)
        for tab in ('nearby', 'mine', 'deliveries'):
            self.assertEqual(self.client.get(reverse('wishlist-list') + f'?tab={tab}').status_code, 200)
        self.client.force_login(self.bob)
        data = self.client.get(reverse('requests-nearby-api')).json()
        self.assertEqual([r['id'] for r in data['requests']], [req.id])
        resp = self.client.post(reverse('request-accept', args=[req.id]))
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(Request.objects.get(pk=req.id).status, Request.ACCEPTED)
        self.assertEqual(self.client.get(reverse('store-into', args=[self.store.id])).status_code, 200)
        self.assertEqual(self.client.get(reverse('home')).status_code, 200)
