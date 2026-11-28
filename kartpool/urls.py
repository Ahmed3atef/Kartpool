from django.contrib import admin
from django.urls import path, include

from .views import healthz, readyz

urlpatterns = [
    path('healthz/', healthz, name='healthz'),
    path('readyz/', readyz, name='readyz'),
    path('admin/', admin.site.urls),
    path('accounts/', include('accounts.urls')),
    path('api/', include('stores.urls')),
    path('wishlist/', include('wishlists.urls')),
    path('', include('home.urls')),
]
