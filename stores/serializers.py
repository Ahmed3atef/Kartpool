from rest_framework import serializers

from .models import Store


class NearbyStoreSerializer(serializers.ModelSerializer):
    distance = serializers.SerializerMethodField()

    class Meta:
        model = Store
        fields = [
            'id', 'name', 'rating', 'opening_hour', 'closing_hour', 'opening_hours',
            'store_type', 'address', 'latitude', 'longitude', 'distance',
        ]

    def get_distance(self, obj):
        # Distance in kilometers; None for stores without a location.
        if getattr(obj, 'distance', None) is None:
            return None
        return round(obj.distance.km, 2)
