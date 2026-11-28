from django.contrib.auth.models import AbstractUser
from django.db import models
from django.db.models import F


class CustomUser(AbstractUser):
    karma_points = models.IntegerField(default=0)

    def add_karma_points(self, points):
        CustomUser.add_karma_points_to(self.pk, points)
        self.refresh_from_db(fields=['karma_points'])

    @staticmethod
    def add_karma_points_to(user_id, points):
        # Atomic increment in SQL, so concurrent updates are not lost.
        CustomUser.objects.filter(pk=user_id).update(karma_points=F('karma_points') + (points or 0))

    def __str__(self):
        return self.username
