from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.gis.geos import Point
from django.http import JsonResponse
from django.urls import reverse_lazy
from django.views import generic
from django.views.decorators.http import require_POST

from .forms import CustomUserCreationForm
from .models import ZONE_RADIUS_CHOICES


class SignUpView(generic.CreateView):
    form_class = CustomUserCreationForm
    success_url = reverse_lazy('home')
    template_name = 'registration/signup.html'

    def form_valid(self, form):
        response = super().form_valid(form)
        # Log the new user in; otherwise "home" just bounces them to the login page.
        login(self.request, self.object, backend='django.contrib.auth.backends.ModelBackend')
        return response


@login_required
@require_POST
def save_zone(request):
    """POST lat, lng, radius_km -> save the user's neighbourhood zone."""
    try:
        lat = float(request.POST['lat'])
        lng = float(request.POST['lng'])
        radius_km = int(request.POST.get('radius_km', request.user.zone_radius_km))
    except (KeyError, TypeError, ValueError):
        return JsonResponse({'error': 'lat, lng and radius_km are required'}, status=400)
    if not (-90 <= lat <= 90 and -180 <= lng <= 180):
        return JsonResponse({'error': 'Invalid coordinates'}, status=400)
    if radius_km not in dict(ZONE_RADIUS_CHOICES):
        return JsonResponse({'error': 'Invalid radius'}, status=400)

    user = request.user
    user.zone_center = Point(lng, lat, srid=4326)
    user.zone_radius_km = radius_km
    user.save(update_fields=['zone_center', 'zone_radius_km'])
    return JsonResponse({'zone': user.zone_as_dict()})
