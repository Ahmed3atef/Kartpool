from django.contrib.gis.db import models
from django.core.validators import MaxValueValidator, MinValueValidator


class Inventory(models.Model):
    item_name = models.CharField(max_length=255)
    price = models.DecimalField(max_digits=10, decimal_places=2)

    def __str__(self):
        return self.item_name


class Store(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    # OpenStreetMap node/way id, so live imports update stores instead of duplicating them.
    osm_type = models.CharField(max_length=10, blank=True, default='')
    osm_id = models.BigIntegerField(null=True, blank=True, db_index=True)
    name = models.CharField(max_length=100)
    rating = models.IntegerField(null = True, blank=True, validators=[MinValueValidator(0), MaxValueValidator(5)])
    store_type = models.CharField(null=True, max_length=50)
    opening_hour = models.TimeField(null=True, blank=True)
    closing_hour = models.TimeField(null=True, blank=True)
    # Free-text OSM opening_hours, e.g. "Mo-Su 08:00-23:00".
    opening_hours = models.CharField(max_length=255, blank=True, default='')
    city = models.CharField(max_length=50, blank=True, default='')
    latitude = models.FloatField(null=True)
    longitude = models.FloatField(null=True)
    location = models.PointField(null=True, srid=4326)
    address = models.CharField(max_length=255, blank=True, default='')
    phone = models.CharField(null=True, blank=True, max_length=100)
    inventory = models.ManyToManyField(Inventory, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['osm_type', 'osm_id'], name='unique_osm_store',
                                    condition=models.Q(osm_id__isnull=False)),
        ]

    def __str__(self):
        return self.name


class SyncedArea(models.Model):
    """An area whose shops were loaded from OpenStreetMap, so we don't query again too soon."""
    center = models.PointField(srid=4326)
    radius_m = models.PositiveIntegerField()
    synced_at = models.DateTimeField(auto_now=True)
    store_count = models.PositiveIntegerField(default=0)

    def __str__(self):
        return f"{self.radius_m / 1000:.1f} km around {self.center.y:.4f},{self.center.x:.4f}"
