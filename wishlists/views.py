from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from . import services
from .models import WishlistItem as Request


def _back(request, fallback):
    """Redirect to ?next= when it is a safe local URL, else to fallback."""
    nxt = request.POST.get('next') or request.GET.get('next')
    if nxt and url_has_allowed_host_and_scheme(nxt, allowed_hosts={request.get_host()}):
        return redirect(nxt)
    return redirect(fallback)


def _run(request, action, *args, success=None):
    try:
        result = action(request.user, *args)
    except services.RequestError as exc:
        messages.error(request, str(exc))
        return None, False
    if success:
        messages.success(request, success)
    return result, True


@login_required
def request_list(request):
    tab = request.GET.get('tab', 'nearby')
    if tab not in ('nearby', 'mine', 'deliveries'):
        tab = 'nearby'
    user = request.user

    nearby = services.nearby_open_requests(user)
    mine = (Request.objects.filter(user=user).exclude(status=Request.DRAFT)
            .select_related('store', 'helper').prefetch_related('item'))
    deliveries = (Request.objects.filter(helper=user)
                  .select_related('store', 'user').prefetch_related('item'))
    drafts = (Request.objects.filter(user=user, status=Request.DRAFT)
              .select_related('store').prefetch_related('item'))

    context = {
        'tab': tab,
        'requests': {'nearby': nearby, 'mine': mine, 'deliveries': deliveries}[tab],
        'drafts': drafts if tab == 'mine' else [],
        'counts': {
            'nearby': nearby.count(),
            'mine': mine.filter(status__in=Request.ACTIVE_STATUSES).count(),
            'deliveries': deliveries.filter(status__in=(Request.ACCEPTED, Request.DELIVERED)).count(),
        },
    }
    return render(request, 'wishlist_list.html', context)


@login_required
@require_POST
def add_item(request, store_id, item_id):
    result, ok = _run(request, services.add_item, store_id, item_id)
    if ok:
        messages.success(request, f"Added {result[1].item_name} to your request.")
    return redirect(reverse('store-into', args=[store_id]) + '#cart')


@login_required
@require_POST
def remove_item(request, request_id, item_id):
    _run(request, services.remove_item, request_id, item_id)
    return _back(request, 'wishlist-list')


@login_required
@require_POST
def post_request(request, request_id):
    _, ok = _run(request, services.post_request, request_id,
                 request.POST.get('karma'), request.POST.get('note', ''),
                 success="Request posted! Helpers in your zone can now see it.")
    if ok:
        return redirect(reverse('wishlist-list') + '?tab=mine')
    return _back(request, 'wishlist-list')


@login_required
@require_POST
def cancel_request(request, request_id):
    result, ok = _run(request, services.cancel_request, request_id)
    if ok:
        messages.success(request, "Request cancelled. Your karma was refunded." if result else "Basket discarded.")
    return _back(request, reverse('wishlist-list') + '?tab=mine')


@login_required
@require_POST
def accept_request(request, request_id):
    _, ok = _run(request, services.accept_request, request_id,
                 success="You accepted the request. Thanks for helping!")
    return redirect(reverse('wishlist-list') + ('?tab=deliveries' if ok else ''))


@login_required
@require_POST
def release_request(request, request_id):
    _run(request, services.release_request, request_id, success="Request given back to the community.")
    return redirect(reverse('wishlist-list') + '?tab=deliveries')


@login_required
@require_POST
def mark_delivered(request, request_id):
    _run(request, services.mark_delivered, request_id,
         success="Marked as delivered. You'll get the karma when the requester confirms.")
    return redirect(reverse('wishlist-list') + '?tab=deliveries')


@login_required
@require_POST
def confirm_received(request, request_id):
    result, _ = _run(request, services.confirm_received, request_id)
    if result:
        messages.success(request, f"Thanks! {result.helper.username} received {result.karma or 0} karma.")
    return redirect(reverse('wishlist-list') + '?tab=mine')


@login_required
def nearby_requests_api(request):
    """Open requests in the user's zone, for the map. Shows the pickup store,
    not the requester's exact delivery point."""
    data = [{
        'id': r.id,
        'user': r.user.username,
        'store': r.store.name,
        'store_lat': r.store.latitude,
        'store_lng': r.store.longitude,
        'items': [i.item_name for i in r.item.all()],
        'karma': r.karma or 0,
        'distance_km': round(r.distance.km, 1),
    } for r in services.nearby_open_requests(request.user)[:100]]
    return JsonResponse({'requests': data})
