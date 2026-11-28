from django.contrib.gis.geos import Point
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from .services import clamp_radius, get_nearby_stores, get_searched_stores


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
    """GET /api/stores/?lat=&lng=&radius_km= -> stores inside the circle.

    Response: {"stores": [...], "radius_km": 3, "osm": "cached"|"syncing"|"backoff"|...}
    While "syncing", shops are being imported from OpenStreetMap: call again
    in a few seconds to get them.
    """

    def get(self, request, *args, **kwargs):
        center = parse_location(request.query_params)
        if center is None:
            return Response(LOCATION_ERROR, status=status.HTTP_400_BAD_REQUEST)
        radius_km = clamp_radius(request.query_params.get('radius_km'))
        stores, osm = get_nearby_stores(center, radius_km)
        return Response({'stores': stores, 'radius_km': radius_km, 'osm': osm})


class SearchStoresView(APIView):
    """GET /api/stores_search/?q=&lat=&lng=[&radius_km=] -> matching stores, nearest first."""

    def get(self, request, *args, **kwargs):
        center = parse_location(request.query_params)
        if center is None:
            return Response(LOCATION_ERROR, status=status.HTTP_400_BAD_REQUEST)
        query = request.query_params.get('q', '').strip()[:100]
        radius_km = request.query_params.get('radius_km')
        radius_km = clamp_radius(radius_km) if radius_km else None
        return Response({'stores': get_searched_stores(query, center, radius_km)})
