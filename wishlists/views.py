from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from accounts.models import CustomUser
from stores.models import Inventory, Store

from .models import WishlistItem

MAX_KARMA = 1000


def parse_karma(raw):
    """Karma offered for an order: a whole number between 0 and MAX_KARMA."""
    try:
        karma = int(raw)
    except (TypeError, ValueError):
        return None
    if 0 <= karma <= MAX_KARMA:
        return karma
    return None


@login_required
@require_POST
def fulfill_wishlist_item(request, item_id):
    with transaction.atomic():
        wishlist_item = get_object_or_404(WishlistItem.objects.select_for_update(), id=item_id)
        if wishlist_item.user_id == request.user.id:
            messages.error(request, "You can't fulfill your own request.")
            return redirect('wishlist-list')
        # Give the karma points to the user who delivered the order.
        CustomUser.add_karma_points_to(request.user.id, wishlist_item.karma or 0)
        wishlist_item.delete()
    messages.success(request, f"Thanks for helping! You earned {wishlist_item.karma or 0} karma.")
    return redirect('home')


@login_required
@require_POST
def add_to_wishlist(request, item_id, store_id):
    store = get_object_or_404(Store, id=store_id)
    # The item must actually be sold by this store.
    store_item = get_object_or_404(Inventory, id=item_id, store=store)

    karma = parse_karma(request.POST.get('karma'))
    if karma is None:
        messages.error(request, f"Karma points must be a whole number from 0 to {MAX_KARMA}.")
        return redirect('store-into', pk=store.id)

    # One open request per user and store; ordering more items adds to it.
    wishlist_item, _ = WishlistItem.objects.get_or_create(user=request.user, store=store)
    wishlist_item.item.add(store_item)
    wishlist_item.karma = karma
    wishlist_item.save(update_fields=['karma'])
    messages.success(request, f"{store_item.item_name} was added to your wishlist.")
    return redirect('wishlist-list')


@login_required
@require_POST
def delete_wishlist(request, wishlist_id):
    # Only the owner can delete; anyone else gets a 404.
    wishlist_item = get_object_or_404(WishlistItem, id=wishlist_id, user=request.user)
    wishlist_item.delete()
    return redirect('wishlist-list')


@login_required
def list_wishlists(request):
    wishlists = (
        WishlistItem.objects
        .select_related('user', 'store')
        .prefetch_related('item')
        .order_by('-created_at')
    )
    return render(request, 'wishlist_list.html', {'wishlists': wishlists})
