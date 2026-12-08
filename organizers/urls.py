from django.urls import path
from . import views

app_name = 'organizers'

urlpatterns = [
    path('dashboard/', views.dashboard_view, name='dashboard'),
    path('events/', views.manage_events_view, name='manage_events'),
    path('events/', views.manage_events_view, name='events'),
    path('events/create/', views.create_event_view, name='create_event'),
    path('events/<int:event_id>/attendees/', views.event_attendees_view, name='event_attendees'),
    path('events/<int:event_id>/check-in/', views.check_in_scanner_view, name='check_in'),
    path('events/<int:event_id>/api/verify-ticket/', views.verify_ticket_api, name='api_verify_ticket'),
]
