from math import asin, cos, radians, sin, sqrt

from django.contrib.auth.mixins import LoginRequiredMixin
from django.urls import reverse
from django.views.generic import DetailView, TemplateView

from accounts.models import ZONE_RADIUS_CHOICES
from stores.models import Store
from wishlists import services as request_services


def haversine_km(a, b):
    """Great-circle distance between two lon/lat Points, in km."""
    lat1, lat2 = radians(a.y), radians(b.y)
    dlat, dlng = lat2 - lat1, radians(b.x - a.x)
    h = sin(dlat / 2) ** 2 + cos(lat1) * cos(lat2) * sin(dlng / 2) ** 2
    return 2 * 6371.0088 * asin(sqrt(h))


class HomePageView(LoginRequiredMixin, TemplateView):
    template_name = "index.html"
    login_url = 'login'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        context['radius_choices'] = ZONE_RADIUS_CHOICES
        context['page_config'] = {
            'zone': user.zone_as_dict(),
            'urls': {
                'stores': reverse('nearby-stores'),
                'search': reverse('store-search'),
                'requests': reverse('requests-nearby-api'),
                'saveZone': reverse('save-zone'),
                'requestsPage': reverse('wishlist-list'),
            },
        }
        return context


class StoreDetailView(LoginRequiredMixin, DetailView):
    model = Store
    queryset = Store.objects.prefetch_related('inventory')
    template_name = 'store_detail.html'
    context_object_name = 'store'
    login_url = 'login'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        draft = request_services.get_draft(user, self.object)
        context['draft'] = draft
        context['draft_items'] = list(draft.item.all()) if draft else []
        context['draft_item_ids'] = {i.id for i in context['draft_items']}
        context['draft_total'] = sum((i.price for i in context['draft_items']), 0)
        context['distance_km'] = None
        if user.has_zone and self.object.location:
            context['distance_km'] = round(haversine_km(user.zone_center, self.object.location), 1)
        return context
