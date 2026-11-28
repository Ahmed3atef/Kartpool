from django.contrib.gis.geos import Point
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from .services import get_nearby_stores, get_searched_stores


def parse_location(query_params):
    """Return a Point from ?lat=&lng=, or None if they are missing or invalid."""
    try:
        lat = float(query_params['lat'])
        lng = float(query_params['lng'])
    except (KeyError, TypeError, ValueError):
        return None
    if not (-90 <= lat <= 90 and -180 <= lng <= 180):
        return None
    return Point(lng, lat, srid=4326)


LOCATION_ERROR = {"error": "Valid 'lat' and 'lng' query parameters are required"}


class NearbyStoresView(APIView):
    def get(self, request, *args, **kwargs):
        user_location = parse_location(request.query_params)
        if user_location is None:
            return Response(LOCATION_ERROR, status=status.HTTP_400_BAD_REQUEST)
        return Response(get_nearby_stores(user_location))


class SearchStoresView(APIView):
    def get(self, request, *args, **kwargs):
        user_location = parse_location(request.query_params)
        if user_location is None:
            return Response(LOCATION_ERROR, status=status.HTTP_400_BAD_REQUEST)
        query = request.query_params.get('q', '').strip()[:100]
        return Response(get_searched_stores(query, user_location), status=status.HTTP_200_OK)
