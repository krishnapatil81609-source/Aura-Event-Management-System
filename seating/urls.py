from django.urls import path
from . import views

app_name = 'seating'

urlpatterns = [
    path('event/<slug:slug>/', views.seat_selection_view, name='select_seats'),
    path('api/event/<slug:slug>/map/', views.seat_map_api, name='api_seat_map'),
    path('api/event/<slug:slug>/map/', views.seat_map_api, name='seat_map_api'),
    path('api/event/<slug:slug>/hold/', views.hold_seats_api, name='api_hold_seats'),
    path('api/event/<slug:slug>/hold/', views.hold_seats_api, name='hold_seats_api'),
    path('api/event/<slug:slug>/book/', views.book_seats_api, name='api_book_seats'),
    path('api/event/<slug:slug>/book/', views.book_seats_api, name='book_seats_api'),
    path('api/event/<slug:slug>/recommend/', views.recommend_seats_api, name='api_recommend_seats'),
]
