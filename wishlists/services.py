"""Delivery request lifecycle. All state changes live here so the rules are in one place.

    draft -> open -> accepted -> delivered -> completed
      |        |         |
      |        +-> cancelled (requester, refund)
      |                  +-> open (helper gives the job back)
      +-> (deleted when emptied or cancelled)

Karma: posting a request takes the offered points from the requester's balance
(held). Confirming delivery gives them to the helper; cancelling refunds them.
"""
from django.contrib.gis.db.models.functions import Distance
from django.contrib.gis.measure import D
from django.db import transaction
from django.utils import timezone

from accounts.models import CustomUser
from stores.models import Inventory, Store

from .models import WishlistItem as Request

MAX_KARMA = 1000
MAX_ITEMS = 20


class RequestError(Exception):
    """A rule was broken; the message is safe to show to the user."""


def parse_karma(raw):
    try:
        karma = int(raw)
    except (TypeError, ValueError):
        raise RequestError(f"Karma points must be a whole number from 0 to {MAX_KARMA}.")
    if not 0 <= karma <= MAX_KARMA:
        raise RequestError(f"Karma points must be a whole number from 0 to {MAX_KARMA}.")
    return karma


def _locked(request_id):
    try:
        return Request.objects.select_for_update().get(pk=request_id)
    except Request.DoesNotExist:
        raise RequestError("That request no longer exists.")


# --- Requester: building and posting a request -----------------------------

def get_draft(user, store):
    return Request.objects.filter(user=user, store=store, status=Request.DRAFT).first()


@transaction.atomic
def add_item(user, store_id, item_id):
    store = Store.objects.filter(pk=store_id).first()
    if store is None:
        raise RequestError("That store no longer exists.")
    item = Inventory.objects.filter(pk=item_id, store=store).first()
    if item is None:
        raise RequestError("This store doesn't sell that item.")
    draft, _ = Request.objects.get_or_create(user=user, store=store, status=Request.DRAFT)
    if draft.item.count() >= MAX_ITEMS:
        raise RequestError(f"A request can have at most {MAX_ITEMS} items.")
    draft.item.add(item)
    return draft, item


@transaction.atomic
def remove_item(user, request_id, item_id):
    req = _locked(request_id)
    if req.user_id != user.id or req.status != Request.DRAFT:
        raise RequestError("You can only change your own unposted requests.")
    req.item.remove(item_id)
    if not req.item.exists():
        req.delete()
        return None
    return req


@transaction.atomic
def post_request(user, request_id, karma_raw, note=''):
    req = _locked(request_id)
    if req.user_id != user.id or req.status != Request.DRAFT:
        raise RequestError("This request can't be posted.")
    if not req.item.exists():
        raise RequestError("Add at least one item first.")
    user.refresh_from_db(fields=['zone_center', 'zone_radius_km', 'karma_points'])
    if not user.has_zone:
        raise RequestError("Set your zone on the map first, so helpers know where to deliver.")
    karma = parse_karma(karma_raw)
    if not CustomUser.take_karma_points_from(user.id, karma):
        raise RequestError(f"You only have {user.karma_points} karma points to offer.")

    req.karma = karma
    req.note = (note or '').strip()[:280]
    req.location = user.zone_center
    req.status = Request.OPEN
    req.posted_at = timezone.now()
    req.save(update_fields=['karma', 'note', 'location', 'status', 'posted_at'])
    return req


@transaction.atomic
def cancel_request(user, request_id):
    req = _locked(request_id)
    if req.user_id != user.id:
        raise RequestError("You can only cancel your own requests.")
    if req.status == Request.DRAFT:
        req.delete()
        return None
    if req.status != Request.OPEN:
        raise RequestError("A helper already accepted this request. Ask them, or wait for them to give it back.")
    CustomUser.add_karma_points_to(user.id, req.karma or 0)  # refund held karma
    req.status = Request.CANCELLED
    req.save(update_fields=['status'])
    return req


@transaction.atomic
def confirm_received(user, request_id):
    req = _locked(request_id)
    if req.user_id != user.id:
        raise RequestError("Only the requester can confirm delivery.")
    if req.status not in (Request.ACCEPTED, Request.DELIVERED) or req.helper_id is None:
        raise RequestError("This request is not waiting for confirmation.")
    CustomUser.add_karma_points_to(req.helper_id, req.karma or 0)
    req.status = Request.COMPLETED
    req.completed_at = timezone.now()
    req.save(update_fields=['status', 'completed_at'])
    return req


# --- Helper: taking and delivering a request --------------------------------

def nearby_open_requests(user):
    """Open requests whose delivery point is inside the user's zone (not their own)."""
    if not user.has_zone:
        return Request.objects.none()
    return (
        Request.objects
        .filter(status=Request.OPEN,
                location__distance_lte=(user.zone_center, D(km=user.zone_radius_km)))
        .exclude(user=user)
        .annotate(distance=Distance('location', user.zone_center))
        .select_related('user', 'store')
        .prefetch_related('item')
        .order_by('distance')
    )


@transaction.atomic
def accept_request(user, request_id):
    req = _locked(request_id)
    if req.user_id == user.id:
        raise RequestError("You can't deliver your own request.")
    if req.status != Request.OPEN:
        raise RequestError("Someone else already took this request.")
    if not nearby_open_requests(user).filter(pk=req.pk).exists():
        raise RequestError("This request is outside your zone.")
    req.status = Request.ACCEPTED
    req.helper = user
    req.accepted_at = timezone.now()
    req.save(update_fields=['status', 'helper', 'accepted_at'])
    return req


@transaction.atomic
def release_request(user, request_id):
    req = _locked(request_id)
    if req.helper_id != user.id or req.status != Request.ACCEPTED:
        raise RequestError("You can only give back a request you accepted and haven't delivered.")
    req.status = Request.OPEN
    req.helper = None
    req.accepted_at = None
    req.save(update_fields=['status', 'helper', 'accepted_at'])
    return req


@transaction.atomic
def mark_delivered(user, request_id):
    req = _locked(request_id)
    if req.helper_id != user.id or req.status != Request.ACCEPTED:
        raise RequestError("Only the helper of an accepted request can mark it delivered.")
    req.status = Request.DELIVERED
    req.delivered_at = timezone.now()
    req.save(update_fields=['status', 'delivered_at'])
    return req
