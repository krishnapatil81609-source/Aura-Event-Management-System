from django.urls import path
from . import views

app_name = 'bookings'

urlpatterns = [
    path('checkout/<slug:slug>/', views.checkout_view, name='checkout'),
    path('confirmation/<str:reference>/', views.booking_confirmation_view, name='confirmation'),
    path('my-tickets/', views.my_tickets_view, name='my_tickets'),
    path('ticket/<uuid:ticket_id>/', views.ticket_detail_view, name='ticket_detail'),
    path('ticket/<uuid:ticket_id>/pdf/', views.download_ticket_pdf_view, name='download_pdf'),
    path('cancel/<str:reference>/', views.cancel_booking_view, name='cancel_booking'),
]
