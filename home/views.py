from django.contrib.auth.mixins import LoginRequiredMixin
from django.views.generic import DetailView, TemplateView

from stores.models import Store


class HomePageView(LoginRequiredMixin, TemplateView):
    template_name = "index.html"
    login_url = 'login'


class StoreDetailView(LoginRequiredMixin, DetailView):
    model = Store
    queryset = Store.objects.prefetch_related('inventory')
    template_name = 'store_detail.html'
    context_object_name = 'store'
    login_url = 'login'
