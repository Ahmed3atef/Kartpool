from django.contrib.gis.admin import GISModelAdmin
from django.contrib import admin
from .models import Inventory, Store, SyncedArea

@admin.register(Store)
class SotreAdmin(GISModelAdmin):
    list_display = ('id','created_at', 'name', 'rating', 'store_type', 'city', 'latitude', 'longitude', 'address', 'phone', 'osm_id')
    search_fields = ('name', 'address', 'store_type')
    list_filter = ('store_type',)
    filter_horizontal = ('inventory',)
    
admin.site.register(Inventory)


@admin.register(SyncedArea)
class SyncedAreaAdmin(GISModelAdmin):
    list_display = ('id', '__str__', 'store_count', 'synced_at')