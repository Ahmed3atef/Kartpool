from django.urls import include, path

from .views import SignUpView, save_zone

urlpatterns = [
    path('', include('django.contrib.auth.urls')),
    path('signup/', SignUpView.as_view(), name='signup'),
    path('zone/', save_zone, name='save-zone'),
]
