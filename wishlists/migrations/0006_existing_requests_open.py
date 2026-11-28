from django.db import migrations
from django.db.models import F


def open_existing_requests(apps, schema_editor):
    """Requests created before the lifecycle existed were all live, so they
    become "open". They had no delivery point, so use the store's location."""
    WishlistItem = apps.get_model('wishlists', 'WishlistItem')
    WishlistItem.objects.filter(karma__isnull=True).update(karma=0)
    for req in WishlistItem.objects.select_related('store').filter(status='draft'):
        req.status = 'open'
        req.posted_at = req.created_at
        req.location = req.store.location
        req.save(update_fields=['status', 'posted_at', 'location'])


class Migration(migrations.Migration):

    dependencies = [
        ('wishlists', '0005_request_lifecycle'),
        ('stores', '0007_link_existing_stores_to_osm'),
    ]

    operations = [
        migrations.RunPython(open_existing_requests, migrations.RunPython.noop),
    ]
