from django.contrib import admin
from django.urls import path, include
from django.views.generic import RedirectView

from .views import healthz, readyz

urlpatterns = [
    path('healthz/', healthz, name='healthz'),
    path('readyz/', readyz, name='readyz'),
    path('admin/', admin.site.urls),
    path('accounts/', include('accounts.urls')),
    path('api/', include('stores.urls')),
    path('requests/', include('wishlists.urls')),
    # Old address of the wishlist page.
    path('wishlist/wishlists/', RedirectView.as_view(pattern_name='wishlist-list', permanent=True)),
    path('', include('home.urls')),
]
