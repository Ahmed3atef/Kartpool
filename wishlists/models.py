from django.conf import settings
from django.contrib.gis.db import models

from stores.models import Inventory, Store


class WishlistItem(models.Model):
    """A delivery request: "please bring me these items from this store".

    Lifecycle:
        draft     -> requester is still adding items (a cart for one store)
        open      -> posted; karma offered is held from the requester's balance
        accepted  -> a helper in the area took the job
        delivered -> the helper says it was delivered
        completed -> the requester confirmed; held karma goes to the helper
        cancelled -> withdrawn by the requester before anyone accepted; karma refunded
    """

    DRAFT = 'draft'
    OPEN = 'open'
    ACCEPTED = 'accepted'
    DELIVERED = 'delivered'
    COMPLETED = 'completed'
    CANCELLED = 'cancelled'
    STATUS_CHOICES = [
        (DRAFT, 'Draft'),
        (OPEN, 'Waiting for a helper'),
        (ACCEPTED, 'Helper on the way'),
        (DELIVERED, 'Delivered'),
        (COMPLETED, 'Completed'),
        (CANCELLED, 'Cancelled'),
    ]
    ACTIVE_STATUSES = (OPEN, ACCEPTED, DELIVERED)

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    store = models.ForeignKey(Store, on_delete=models.CASCADE)
    item = models.ManyToManyField(Inventory)
    karma = models.IntegerField(null=True, blank=True)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=DRAFT, db_index=True)
    helper = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                               on_delete=models.SET_NULL, related_name='deliveries')
    # Where to deliver: the requester's zone center when the request was posted.
    location = models.PointField(null=True, blank=True, srid=4326)
    note = models.CharField(max_length=280, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    posted_at = models.DateTimeField(null=True, blank=True)
    accepted_at = models.DateTimeField(null=True, blank=True)
    delivered_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']

    @property
    def total_price(self):
        return sum((i.price for i in self.item.all()), 0)

    @property
    def status_badge(self):
        return {
            self.DRAFT: 'secondary', self.OPEN: 'primary', self.ACCEPTED: 'warning',
            self.DELIVERED: 'info', self.COMPLETED: 'success', self.CANCELLED: 'dark',
        }[self.status]

    def __str__(self):
        items = [item.item_name for item in self.item.all()]
        return f"{self.user} wants {items} from {self.store.name} ({self.status})"
