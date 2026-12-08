from django.urls import path
from . import views

app_name = 'admin_dashboard'

urlpatterns = [
    # Auth
    path('login/', views.admin_login_view, name='login'),
    path('logout/', views.admin_logout_view, name='logout'),

    # Executive Dashboard Home
    path('', views.dashboard_home_view, name='dashboard'),

    # Users Management CRUD
    path('users/', views.users_list_view, name='users_list'),
    path('users/create/', views.user_create_view, name='user_create'),
    path('users/<int:user_id>/', views.user_detail_view, name='user_detail'),
    path('users/<int:user_id>/edit/', views.user_edit_view, name='user_edit'),
    path('users/<int:user_id>/delete/', views.user_delete_view, name='user_delete'),

    # Events Management & Approvals CRUD
    path('events/', views.events_list_view, name='events_list'),
    path('events/approvals/', views.event_approvals_list_view, name='event_approvals'),
    path('events/create/', views.event_create_view, name='event_create'),
    path('events/<int:event_id>/', views.event_detail_view, name='event_detail'),
    path('events/<int:event_id>/edit/', views.event_edit_view, name='event_edit'),
    path('events/<int:event_id>/delete/', views.event_delete_view, name='event_delete'),
    path('events/<int:event_id>/approve/', views.event_approve_view, name='event_approve'),
    path('events/<int:event_id>/reject/', views.event_reject_view, name='event_reject'),

    # Seats Management CRUD
    path('seats/', views.seats_list_view, name='seats_list'),
    path('seats/<int:seat_id>/', views.seat_detail_view, name='seat_detail'),
    path('seats/<int:seat_id>/edit/', views.seat_edit_view, name='seat_edit'),
    path('seats/<int:seat_id>/delete/', views.seat_delete_view, name='seat_delete'),

    # Bookings Management CRUD
    path('bookings/', views.bookings_list_view, name='bookings_list'),
    path('bookings/<int:booking_id>/', views.booking_detail_view, name='booking_detail'),
    path('bookings/<int:booking_id>/edit/', views.booking_edit_view, name='booking_edit'),
    path('bookings/<int:booking_id>/delete/', views.booking_delete_view, name='booking_delete'),

    # Reviews & Ratings CRUD
    path('reviews/', views.reviews_list_view, name='reviews_list'),
    path('reviews/<int:review_id>/', views.review_detail_view, name='review_detail'),
    path('reviews/<int:review_id>/edit/', views.review_edit_view, name='review_edit'),
    path('reviews/<int:review_id>/delete/', views.review_delete_view, name='review_delete'),

    # Notifications CRUD
    path('notifications/', views.notifications_list_view, name='notifications_list'),
    path('notifications/create/', views.notification_create_view, name='notification_create'),
    path('notifications/<int:notification_id>/', views.notification_detail_view, name='notification_detail'),
    path('notifications/<int:notification_id>/delete/', views.notification_delete_view, name='notification_delete'),

    # Contact Messages CRUD
    path('contact-messages/', views.contact_messages_list_view, name='contact_messages_list'),
    path('contact-messages/<int:message_id>/', views.contact_message_detail_view, name='contact_message_detail'),
    path('contact-messages/<int:message_id>/toggle-read/', views.contact_message_toggle_read_view, name='contact_message_toggle_read'),
    path('contact-messages/<int:message_id>/delete/', views.contact_message_delete_view, name='contact_message_delete'),
]
