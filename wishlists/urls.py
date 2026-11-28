from django.urls import path

from . import views

urlpatterns = [
    path('', views.request_list, name='wishlist-list'),
    path('nearby.json', views.nearby_requests_api, name='requests-nearby-api'),
    path('add/<int:store_id>/<int:item_id>/', views.add_item, name='request-add-item'),
    path('<int:request_id>/remove/<int:item_id>/', views.remove_item, name='request-remove-item'),
    path('<int:request_id>/post/', views.post_request, name='request-post'),
    path('<int:request_id>/cancel/', views.cancel_request, name='request-cancel'),
    path('<int:request_id>/accept/', views.accept_request, name='request-accept'),
    path('<int:request_id>/release/', views.release_request, name='request-release'),
    path('<int:request_id>/delivered/', views.mark_delivered, name='request-delivered'),
    path('<int:request_id>/confirm/', views.confirm_received, name='request-confirm'),
]
