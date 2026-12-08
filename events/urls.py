from django.urls import path
from . import views

app_name = 'events'

urlpatterns = [
    path('', views.event_list_view, name='list'),
    path('<slug:slug>/', views.event_detail_view, name='detail'),
    path('<slug:slug>/review/', views.submit_review_view, name='submit_review'),
    path('api/<int:event_id>/bookmark/', views.toggle_bookmark_api, name='api_toggle_bookmark'),
]
