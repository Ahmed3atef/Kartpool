from django.contrib import admin

from .models import WishlistItem


@admin.register(WishlistItem)
class RequestAdmin(admin.ModelAdmin):
    list_display = ('id', 'user', 'store', 'status', 'karma', 'helper', 'posted_at', 'completed_at')
    list_filter = ('status',)
    search_fields = ('user__username', 'helper__username', 'store__name')
    raw_id_fields = ('user', 'helper', 'store')
    filter_horizontal = ('item',)
