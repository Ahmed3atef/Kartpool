from django.contrib.auth.models import AbstractUser
from django.contrib.gis.db import models
from django.db.models import F

ZONE_RADIUS_CHOICES = [(1, '1 km'), (3, '3 km'), (5, '5 km'), (10, '10 km')]
DEFAULT_ZONE_RADIUS_KM = 3
WELCOME_KARMA = 20


class CustomUser(AbstractUser):
    # Spendable karma. Points offered on an open request are taken out of this
    # balance (held) and only given to the helper when delivery is confirmed.
    karma_points = models.IntegerField(default=WELCOME_KARMA)

    # The user's neighbourhood: stores and requests are shown inside this circle,
    # and the user's own requests are delivered to its center.
    zone_center = models.PointField(null=True, blank=True, srid=4326)
    zone_radius_km = models.PositiveSmallIntegerField(
        choices=ZONE_RADIUS_CHOICES, default=DEFAULT_ZONE_RADIUS_KM)

    @property
    def has_zone(self):
        return self.zone_center is not None

    def zone_as_dict(self):
        if not self.has_zone:
            return None
        return {
            'lat': self.zone_center.y,
            'lng': self.zone_center.x,
            'radius_km': self.zone_radius_km,
        }

    def add_karma_points(self, points):
        CustomUser.add_karma_points_to(self.pk, points)
        self.refresh_from_db(fields=['karma_points'])

    @staticmethod
    def add_karma_points_to(user_id, points):
        # Atomic increment in SQL, so concurrent updates are not lost.
        CustomUser.objects.filter(pk=user_id).update(karma_points=F('karma_points') + (points or 0))

    @staticmethod
    def take_karma_points_from(user_id, points):
        """Atomically remove points if the balance allows it. Returns True on success."""
        if not points:
            return True
        return CustomUser.objects.filter(pk=user_id, karma_points__gte=points).update(
            karma_points=F('karma_points') - points) == 1

    def __str__(self):
        return self.username
