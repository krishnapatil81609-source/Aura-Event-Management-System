import uuid
from decimal import Decimal
from django.shortcuts import render, get_object_or_404, redirect
from django.contrib.auth import authenticate, login, logout
from django.contrib import messages
from django.db import transaction
from django.db.models import Count, Avg, Q, Sum
from django.core.paginator import Paginator
from django.utils import timezone
from django.http import JsonResponse
from django.urls import reverse

from users.models import User, Notification
from events.models import Event, Category, Venue, TicketTier, EventReview
from seating.models import Seat, SeatLayout, SeatHold
from seating.utils import generate_default_seat_layout
from bookings.models import Booking, Ticket
from core.models import ContactMessage

from .decorators import admin_required
from .forms import (
    AdminLoginForm, AdminUserForm, AdminEventForm, AdminSeatForm,
    AdminBookingForm, AdminReviewForm, AdminNotificationForm, AdminContactMessageForm
)

# ==============================================================================
# AUTHENTICATION & LOGIN
# ==============================================================================

def admin_login_view(request):
    """Secure Admin Portal Login."""
    if request.user.is_authenticated:
        if request.user.is_superuser and request.user.is_active:
            return redirect('admin_dashboard:dashboard')
        messages.error(request, "Access Restricted: Only the Main Superuser Administrator has access.")
        return redirect('core:home')

    next_url = request.GET.get('next', 'admin_dashboard:dashboard')

    if request.method == 'POST':
        form = AdminLoginForm(request.POST)
        if form.is_valid():
            username = form.cleaned_data['username'].strip()
            password = form.cleaned_data['password']
            user = authenticate(request, username=username, password=password)

            if user is not None:
                if user.is_superuser and user.is_active:
                    login(request, user, backend='users.backends.EmailOrUsernameModelBackend')
                    messages.success(request, f"Welcome to the Executive Admin Dashboard, {user.get_display_name()}!")
                    return redirect(next_url if next_url != 'admin_dashboard:dashboard' else 'admin_dashboard:dashboard')
                else:
                    messages.error(request, "Access Restricted: Only the authorized Main Superuser Administrator can enter the admin portal.")
            else:
                messages.error(request, "Invalid administrator credentials. Please check your username/email and password.")
    else:
        form = AdminLoginForm()

    return render(request, 'admin_dashboard/login.html', {'form': form, 'next': next_url})


@admin_required
def admin_logout_view(request):
    """Admin Logout."""
    logout(request)
    messages.info(request, "You have been logged out of the Admin Dashboard.")
    return redirect('admin_dashboard:login')


# ==============================================================================
# DASHBOARD OVERVIEW & LIVE METRICS
# ==============================================================================

@admin_required
def dashboard_home_view(request):
    """Executive Dashboard with dynamic real-time ORM analytics and recent activity."""
    now = timezone.now()

    # Dynamic ORM Metrics
    total_users = User.objects.count()
    total_events = Event.objects.count()
    upcoming_events = Event.objects.filter(event_date__gte=now).count()
    past_events = Event.objects.filter(event_date__lt=now).count()
    pending_events = Event.objects.filter(status='PENDING').count()
    approved_events = Event.objects.filter(status__in=['APPROVED', 'PUBLISHED']).count()
    rejected_events = Event.objects.filter(status='REJECTED').count()

    total_bookings = Booking.objects.count()
    total_seats = Seat.objects.count()
    available_seats = Seat.objects.filter(status='AVAILABLE').count()
    booked_seats = Seat.objects.filter(status='BOOKED').count()
    total_reviews = EventReview.objects.count()
    
    avg_rating_val = EventReview.objects.aggregate(Avg('rating'))['rating__avg']
    avg_rating = round(avg_rating_val, 1) if avg_rating_val else 4.9

    total_revenue_val = Booking.objects.filter(payment_status='PAID').aggregate(Sum('total_amount'))['total_amount__sum']
    total_revenue = total_revenue_val if total_revenue_val else Decimal('0.00')

    total_messages = ContactMessage.objects.count()
    unread_messages = ContactMessage.objects.filter(is_read=False).count()

    # Event-wise Inventory, Seat Availability, and Booking Analytics
    all_events_for_breakdown = Event.objects.select_related('venue', 'category', 'organizer').prefetch_related('seats', 'bookings').order_by('-event_date')[:15]
    event_breakdown = []
    for ev in all_events_for_breakdown:
        ev_seats = ev.seats.all()
        ev_total_seats = ev_seats.count()
        ev_booked_seats = ev_seats.filter(status='BOOKED').count()
        ev_avail_seats = ev_seats.filter(status='AVAILABLE').count()
        ev_bookings_count = ev.bookings.count()
        ev_revenue = ev.bookings.filter(payment_status='PAID').aggregate(Sum('total_amount'))['total_amount__sum'] or Decimal('0.00')
        event_breakdown.append({
            'event': ev,
            'total_seats': ev_total_seats,
            'booked_seats': ev_booked_seats,
            'avail_seats': ev_avail_seats,
            'bookings_count': ev_bookings_count,
            'revenue': ev_revenue,
            'is_upcoming': ev.event_date >= now,
        })

    # Activity Feeds
    recent_bookings = Booking.objects.select_related('user', 'event').order_by('-created_at')[:10]
    recent_events = Event.objects.select_related('venue', 'organizer', 'category').order_by('-created_at')[:5]
    pending_approval_events = Event.objects.filter(status='PENDING').select_related('venue', 'organizer', 'category').order_by('-created_at')[:5]
    recent_messages = ContactMessage.objects.order_by('-created_at')[:5]
    recent_reviews = EventReview.objects.select_related('user', 'event').order_by('-created_at')[:5]

    stats = {
        'total_users': total_users,
        'total_events': total_events,
        'upcoming_events': upcoming_events,
        'past_events': past_events,
        'pending_events': pending_events,
        'approved_events': approved_events,
        'rejected_events': rejected_events,
        'total_bookings': total_bookings,
        'total_seats': total_seats,
        'available_seats': available_seats,
        'booked_seats': booked_seats,
        'total_reviews': total_reviews,
        'avg_rating': avg_rating,
        'total_revenue': total_revenue,
        'total_messages': total_messages,
        'unread_messages': unread_messages,
    }

    context = {
        'stats': stats,
        'event_breakdown': event_breakdown,
        'recent_bookings': recent_bookings,
        'recent_events': recent_events,
        'pending_approval_events': pending_approval_events,
        'recent_messages': recent_messages,
        'recent_reviews': recent_reviews,
    }
    return render(request, 'admin_dashboard/dashboard.html', context)


# ==============================================================================
# USERS MANAGEMENT CRUD
# ==============================================================================

@admin_required
def users_list_view(request):
    """Browse, search, and filter all registered users with pagination."""
    query = request.GET.get('q', '').strip()
    role_filter = request.GET.get('role', '')
    status_filter = request.GET.get('status', '')

    users_qs = User.objects.all().order_by('-date_joined')

    if query:
        users_qs = users_qs.filter(
            Q(username__icontains=query) |
            Q(email__icontains=query) |
            Q(first_name__icontains=query) |
            Q(last_name__icontains=query)
        )

    if role_filter == 'staff':
        users_qs = users_qs.filter(is_staff=True)
    elif role_filter == 'organizer':
        users_qs = users_qs.filter(is_organizer=True)
    elif role_filter == 'attendee':
        users_qs = users_qs.filter(is_attendee=True)

    if status_filter == 'verified':
        users_qs = users_qs.filter(is_verified=True)
    elif status_filter == 'unverified':
        users_qs = users_qs.filter(is_verified=False)
    elif status_filter == 'inactive':
        users_qs = users_qs.filter(is_active=False)

    paginator = Paginator(users_qs, 15)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)

    context = {
        'page_obj': page_obj,
        'query': query,
        'role_filter': role_filter,
        'status_filter': status_filter,
        'total_count': paginator.count,
    }
    return render(request, 'admin_dashboard/users/list.html', context)


@admin_required
def user_create_view(request):
    """Create a new user account."""
    if request.method == 'POST':
        form = AdminUserForm(request.POST, request.FILES)
        if form.is_valid():
            user = form.save()
            messages.success(request, f"User account '{user.username}' created successfully.")
            return redirect('admin_dashboard:user_detail', user_id=user.id)
        else:
            messages.error(request, "Please correct the errors below.")
    else:
        form = AdminUserForm()

    return render(request, 'admin_dashboard/users/form.html', {'form': form, 'title': 'Create New User Account'})


@admin_required
def user_detail_view(request, user_id):
    """View complete profile, bookings history, and activity of a user."""
    user = get_object_or_404(User, id=user_id)
    bookings = user.bookings.select_related('event').order_by('-created_at')[:10]
    reviews = user.reviews.select_related('event').order_by('-created_at')[:10]
    notifications = user.notifications.order_by('-created_at')[:10]

    context = {
        'target_user': user,
        'bookings': bookings,
        'reviews': reviews,
        'notifications': notifications,
    }
    return render(request, 'admin_dashboard/users/detail.html', context)


@admin_required
def user_edit_view(request, user_id):
    """Edit existing user account details."""
    user = get_object_or_404(User, id=user_id)
    if request.method == 'POST':
        form = AdminUserForm(request.POST, request.FILES, instance=user)
        if form.is_valid():
            form.save()
            messages.success(request, f"User account '{user.username}' updated successfully.")
            return redirect('admin_dashboard:user_detail', user_id=user.id)
        else:
            messages.error(request, "Please correct the errors in the form.")
    else:
        form = AdminUserForm(instance=user)

    return render(request, 'admin_dashboard/users/form.html', {
        'form': form,
        'target_user': user,
        'title': f'Edit User: {user.username}'
    })


@admin_required
def user_delete_view(request, user_id):
    """Delete user account with safety check."""
    user = get_object_or_404(User, id=user_id)
    if user == request.user:
        messages.error(request, "Security Policy: You cannot delete your own active administrator account.")
        return redirect('admin_dashboard:user_detail', user_id=user.id)

    if request.method == 'POST':
        username = user.username
        user.delete()
        messages.success(request, f"User account '{username}' has been permanently removed.")
        return redirect('admin_dashboard:users_list')

    return render(request, 'admin_dashboard/users/confirm_delete.html', {'target_user': user})


# ==============================================================================
# EVENTS MANAGEMENT CRUD
# ==============================================================================

@admin_required
def events_list_view(request):
    """Browse, search, and filter all platform events."""
    query = request.GET.get('q', '').strip()
    status_filter = request.GET.get('status', '')
    category_filter = request.GET.get('category', '')

    events_qs = Event.objects.select_related('venue', 'category', 'organizer').order_by('-event_date')

    if query:
        events_qs = events_qs.filter(
            Q(title__icontains=query) |
            Q(organizer__username__icontains=query) |
            Q(venue__name__icontains=query)
        )

    if status_filter:
        events_qs = events_qs.filter(status=status_filter)

    if category_filter:
        events_qs = events_qs.filter(category__slug=category_filter)

    paginator = Paginator(events_qs, 12)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)

    categories = Category.objects.all()

    context = {
        'page_obj': page_obj,
        'query': query,
        'status_filter': status_filter,
        'category_filter': category_filter,
        'categories': categories,
        'total_count': paginator.count,
    }
    return render(request, 'admin_dashboard/events/list.html', context)


@admin_required
def event_create_view(request):
    """Create a new event and auto-generate ticket tiers and 3D seat layout."""
    if request.method == 'POST':
        form = AdminEventForm(request.POST, request.FILES)
        if form.is_valid():
            event = form.save(commit=False)

            venue_name = (form.cleaned_data.get('venue_name') or request.POST.get('venue_name', '')).strip()
            venue_address = (form.cleaned_data.get('venue_address') or request.POST.get('venue_address', '')).strip()
            venue_city = (form.cleaned_data.get('venue_city') or request.POST.get('venue_city', '')).strip()
            maps_url = (form.cleaned_data.get('google_maps_url') or request.POST.get('google_maps_url', '')).strip()

            if venue_name:
                venue = Venue.objects.filter(name__iexact=venue_name, city__iexact=venue_city).first()
                if not venue:
                    venue = Venue.objects.create(
                        name=venue_name,
                        address=venue_address or 'Venue Address',
                        city=venue_city or 'City Center',
                        google_maps_url=maps_url,
                        total_capacity=100
                    )
                else:
                    if venue_address:
                        venue.address = venue_address
                    if maps_url and not venue.google_maps_url:
                        venue.google_maps_url = maps_url
                    venue.save()
                event.venue = venue
            elif form.cleaned_data.get('venue'):
                event.venue = form.cleaned_data['venue']

            if maps_url:
                event.google_maps_url = maps_url

            event.save()

            total_seats_raw = request.POST.get('total_seats') or form.cleaned_data.get('total_seats')
            try:
                parsed_total_seats = int(total_seats_raw) if total_seats_raw else 100
                if parsed_total_seats <= 0:
                    parsed_total_seats = 100
            except (ValueError, TypeError):
                parsed_total_seats = 100

            parsed_total_seats = max(1, min(parsed_total_seats, 5000))

            if event.venue:
                event.venue.total_capacity = max(event.venue.total_capacity, parsed_total_seats)
                event.venue.save()

            # Ensure default tier exists without pricing requirement
            if not event.tiers.exists():
                vip_cap = max(1, parsed_total_seats // 4)
                prem_cap = max(1, parsed_total_seats // 3)
                std_cap = max(1, parsed_total_seats - vip_cap - prem_cap)
                TicketTier.objects.create(
                    event=event,
                    name='VIP Diamond',
                    tier_type='VIP',
                    price=Decimal('0.00'),
                    capacity=vip_cap,
                    color_code='#8B5CF6'
                )
                TicketTier.objects.create(
                    event=event,
                    name='Premium Center',
                    tier_type='PREMIUM',
                    price=Decimal('0.00'),
                    capacity=prem_cap,
                    color_code='#3B82F6'
                )
                TicketTier.objects.create(
                    event=event,
                    name='Standard Reserve',
                    tier_type='STANDARD',
                    price=Decimal('0.00'),
                    capacity=std_cap,
                    color_code='#10B981'
                )

            # Auto-generate 3D Seat Layout with exact seat count matching user input
            generate_default_seat_layout(event, total_seats=parsed_total_seats)
            if event.seats.count() != parsed_total_seats:
                event.seats.all().delete()
                generate_default_seat_layout(event, total_seats=parsed_total_seats)

            event.seats.all().update(status='AVAILABLE')
            SeatHold.objects.filter(seat__event=event).delete()

            messages.success(request, f"Event '{event.title}' created with exactly {parsed_total_seats} seats.")
            return redirect('admin_dashboard:event_detail', event_id=event.id)
        else:
            messages.error(request, "Please resolve the errors below.")
    else:
        form = AdminEventForm(initial={'organizer': request.user, 'status': 'PUBLISHED', 'total_seats': 100})

    return render(request, 'admin_dashboard/events/form.html', {'form': form, 'title': 'Create New Event'})


@admin_required
def event_detail_view(request, event_id):
    """Detailed showcase of event metrics, tiers, seats, and bookings."""
    event = get_object_or_404(
        Event.objects.select_related('venue', 'category', 'organizer'),
        id=event_id
    )
    tiers = event.tiers.all()
    bookings = event.bookings.select_related('user').order_by('-created_at')[:15]
    reviews = event.reviews.select_related('user').order_by('-created_at')[:10]

    # Ensure layout exists
    if not hasattr(event, 'seat_layout') or event.seats.count() == 0:
        generate_default_seat_layout(event)

    all_seats = list(Seat.objects.filter(event=event).select_related('tier').order_by('grid_row', 'grid_col'))
    tickets = Ticket.objects.filter(booking__event=event, booking__payment_status='PAID').select_related('booking__user', 'tier')
    tickets_by_seat_id = {t.seat_id: t for t in tickets if t.seat_id}

    seats_with_booking = []
    for s in all_seats:
        t = tickets_by_seat_id.get(s.id)
        seats_with_booking.append({
            'seat': s,
            'ticket': t,
            'booked_by': t.attendee_name if t else (t.booking.billing_name if (t and t.booking) else None),
            'user_email': t.booking.user.email if (t and t.booking and t.booking.user) else None,
            'booking_ref': t.booking.booking_reference if (t and t.booking) else None,
            'booking_date': t.booking.created_at if (t and t.booking) else None,
        })

    seats_count = len(all_seats)
    booked_count = sum(1 for s in all_seats if s.status == 'BOOKED')
    avail_count = sum(1 for s in all_seats if s.status == 'AVAILABLE')

    context = {
        'event': event,
        'tiers': tiers,
        'bookings': bookings,
        'reviews': reviews,
        'all_seats': all_seats,
        'seats_with_booking': seats_with_booking,
        'seats_count': seats_count,
        'avail_count': avail_count,
        'booked_count': booked_count,
    }
    return render(request, 'admin_dashboard/events/detail.html', context)



@admin_required
def event_edit_view(request, event_id):
    """Edit existing event."""
    event = get_object_or_404(Event, id=event_id)
    if request.method == 'POST':
        form = AdminEventForm(request.POST, request.FILES, instance=event)
        if form.is_valid():
            event = form.save(commit=False)

            venue_name = (form.cleaned_data.get('venue_name') or request.POST.get('venue_name', '')).strip()
            venue_address = (form.cleaned_data.get('venue_address') or request.POST.get('venue_address', '')).strip()
            venue_city = (form.cleaned_data.get('venue_city') or request.POST.get('venue_city', '')).strip()
            maps_url = (form.cleaned_data.get('google_maps_url') or request.POST.get('google_maps_url', '')).strip()

            if venue_name:
                venue = Venue.objects.filter(name__iexact=venue_name, city__iexact=venue_city).first()
                if not venue:
                    venue = Venue.objects.create(
                        name=venue_name,
                        address=venue_address or 'Venue Address',
                        city=venue_city or 'City Center',
                        google_maps_url=maps_url,
                        total_capacity=100
                    )
                else:
                    if venue_address:
                        venue.address = venue_address
                    if maps_url and not venue.google_maps_url:
                        venue.google_maps_url = maps_url
                    venue.save()
                event.venue = venue
            elif form.cleaned_data.get('venue'):
                event.venue = form.cleaned_data['venue']

            if maps_url:
                event.google_maps_url = maps_url

            event.save()
            messages.success(request, f"Event '{event.title}' updated successfully.")
            return redirect('admin_dashboard:event_detail', event_id=event.id)
        else:
            messages.error(request, "Please correct the errors in the event form.")
    else:
        form = AdminEventForm(instance=event)

    return render(request, 'admin_dashboard/events/form.html', {
        'form': form,
        'event': event,
        'title': f'Edit Event: {event.title}'
    })


@admin_required
def event_delete_view(request, event_id):
    """Delete an event and all associated bookings, tickets, and seat inventory."""
    event = get_object_or_404(Event, id=event_id)
    if request.method == 'POST':
        title = event.title
        with transaction.atomic():
            Ticket.objects.filter(booking__event=event).delete()
            Booking.objects.filter(event=event).delete()
            Seat.objects.filter(event=event).delete()
            SeatLayout.objects.filter(event=event).delete()
            TicketTier.objects.filter(event=event).delete()
            event.delete()
        messages.success(request, f"Event '{title}' and all associated seat inventory were deleted.")
        return redirect('admin_dashboard:events_list')

    return render(request, 'admin_dashboard/events/confirm_delete.html', {'event': event})



@admin_required
def event_approvals_list_view(request):
    """Dedicated Event Approval Management Console."""
    status_filter = request.GET.get('status', 'PENDING')
    query = request.GET.get('q', '').strip()

    events_qs = Event.objects.select_related('venue', 'category', 'organizer').order_by('-created_at')

    if status_filter != 'ALL':
        if status_filter == 'APPROVED':
            events_qs = events_qs.filter(status__in=['APPROVED', 'PUBLISHED'])
        else:
            events_qs = events_qs.filter(status=status_filter)

    if query:
        events_qs = events_qs.filter(
            Q(title__icontains=query) |
            Q(organizer__username__icontains=query) |
            Q(venue__name__icontains=query)
        )

    pending_count = Event.objects.filter(status='PENDING').count()
    approved_count = Event.objects.filter(status__in=['APPROVED', 'PUBLISHED']).count()
    rejected_count = Event.objects.filter(status='REJECTED').count()

    paginator = Paginator(events_qs, 12)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)

    context = {
        'page_obj': page_obj,
        'status_filter': status_filter,
        'query': query,
        'pending_count': pending_count,
        'approved_count': approved_count,
        'rejected_count': rejected_count,
        'total_count': paginator.count,
    }
    return render(request, 'admin_dashboard/events/approvals.html', context)


@admin_required
def event_approve_view(request, event_id):
    """Approve a pending event, making it live on the public website."""
    event = get_object_or_404(Event, id=event_id)
    if request.method == 'POST':
        event.status = 'APPROVED'
        event.admin_reviewed_by = request.user
        event.admin_reviewed_at = timezone.now()
        event.rejection_reason = ''
        event.save(update_fields=['status', 'admin_reviewed_by', 'admin_reviewed_at', 'rejection_reason'])

        # Ensure seat layout is present and all seats are AVAILABLE
        if not hasattr(event, 'seat_layout') or event.seats.count() == 0:
            generate_default_seat_layout(event)
        event.seats.all().update(status='AVAILABLE')
        SeatHold.objects.filter(seat__event=event).delete()

        # Notify the organizer
        Notification.objects.create(
            user=event.organizer,
            title=f"🎉 Event Approved: {event.title}",
            message=f"Great news! Your event '{event.title}' has been approved by admin and is now published live on the website.",
            notification_type='SYSTEM',
            link=f"/events/{event.slug}/"
        )

        messages.success(request, f"Event '{event.title}' has been APPROVED and is now live on the public website.")
        return redirect('admin_dashboard:event_approvals')

    return redirect('admin_dashboard:event_detail', event_id=event.id)


@admin_required
def event_reject_view(request, event_id):
    """Reject an event with an optional reason."""
    event = get_object_or_404(Event, id=event_id)
    if request.method == 'POST':
        reason = request.POST.get('rejection_reason', '').strip() or 'Event does not meet platform criteria or requirements.'
        event.status = 'REJECTED'
        event.rejection_reason = reason
        event.admin_reviewed_by = request.user
        event.admin_reviewed_at = timezone.now()
        event.save(update_fields=['status', 'rejection_reason', 'admin_reviewed_by', 'admin_reviewed_at'])

        # Notify the organizer
        Notification.objects.create(
            user=event.organizer,
            title=f"⚠️ Event Update: {event.title}",
            message=f"Your event '{event.title}' was reviewed and not approved. Reason: {reason}",
            notification_type='SYSTEM',
            link="/organizer/events/"
        )

        messages.info(request, f"Event '{event.title}' has been marked as REJECTED.")
        return redirect('admin_dashboard:event_approvals')

    return redirect('admin_dashboard:event_detail', event_id=event.id)


# ==============================================================================
# SEATS MANAGEMENT CRUD
# ==============================================================================

@admin_required
def seats_list_view(request):
    """Browse and filter seats across events."""
    event_id = request.GET.get('event', '')
    status_filter = request.GET.get('status', '')
    query = request.GET.get('q', '').strip()

    seats_qs = Seat.objects.select_related('layout__event', 'tier').order_by('layout__event__title', 'grid_row', 'grid_col')

    if event_id:
        seats_qs = seats_qs.filter(layout__event_id=event_id)

    if status_filter:
        seats_qs = seats_qs.filter(status=status_filter)

    if query:
        seats_qs = seats_qs.filter(
            Q(row_label__icontains=query) |
            Q(layout__event__title__icontains=query)
        )

    paginator = Paginator(seats_qs, 25)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)

    events = Event.objects.filter(seat_layout__isnull=False).only('id', 'title')

    context = {
        'page_obj': page_obj,
        'events': events,
        'selected_event_id': int(event_id) if event_id and event_id.isdigit() else '',
        'status_filter': status_filter,
        'query': query,
        'total_count': paginator.count,
    }
    return render(request, 'admin_dashboard/seats/list.html', context)


@admin_required
def seat_detail_view(request, seat_id):
    """View seat information, tier details, and active tickets."""
    seat = get_object_or_404(
        Seat.objects.select_related('layout__event', 'tier'),
        id=seat_id
    )
    active_ticket = Ticket.objects.filter(seat=seat, booking__payment_status='PAID').select_related('booking__user').first()

    context = {
        'seat': seat,
        'active_ticket': active_ticket,
    }
    return render(request, 'admin_dashboard/seats/detail.html', context)


@admin_required
def seat_edit_view(request, seat_id):
    """Edit seat properties."""
    seat = get_object_or_404(Seat, id=seat_id)
    if request.method == 'POST':
        form = AdminSeatForm(request.POST, instance=seat)
        if form.is_valid():
            form.save()
            messages.success(request, f"Seat {seat.seat_code} updated successfully.")
            return redirect('admin_dashboard:seat_detail', seat_id=seat.id)
        else:
            messages.error(request, "Please correct the errors in the form.")
    else:
        form = AdminSeatForm(instance=seat)

    return render(request, 'admin_dashboard/seats/form.html', {
        'form': form,
        'seat': seat,
        'title': f'Edit Seat: {seat.seat_code} ({seat.layout.event.title})'
    })


@admin_required
def seat_delete_view(request, seat_id):
    """Delete a seat."""
    seat = get_object_or_404(Seat, id=seat_id)
    if request.method == 'POST':
        code = seat.seat_code
        event_title = seat.layout.event.title
        seat.delete()
        messages.success(request, f"Seat {code} for '{event_title}' was deleted.")
        return redirect('admin_dashboard:seats_list')

    return render(request, 'admin_dashboard/seats/confirm_delete.html', {'seat': seat})


# ==============================================================================
# BOOKINGS MANAGEMENT CRUD
# ==============================================================================

@admin_required
def bookings_list_view(request):
    """Browse, search, and filter all customer bookings."""
    query = request.GET.get('q', '').strip()
    status_filter = request.GET.get('status', '')
    event_id = request.GET.get('event', '')

    bookings_qs = Booking.objects.select_related('user', 'event').prefetch_related('tickets__seat').order_by('-created_at')

    if query:
        bookings_qs = bookings_qs.filter(
            Q(booking_reference__icontains=query) |
            Q(user__username__icontains=query) |
            Q(contact_email__icontains=query) |
            Q(billing_name__icontains=query)
        )

    if status_filter:
        bookings_qs = bookings_qs.filter(payment_status=status_filter)

    if event_id:
        bookings_qs = bookings_qs.filter(event_id=event_id)

    paginator = Paginator(bookings_qs, 15)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)

    events = Event.objects.all().only('id', 'title')

    context = {
        'page_obj': page_obj,
        'events': events,
        'selected_event_id': int(event_id) if event_id and event_id.isdigit() else '',
        'status_filter': status_filter,
        'query': query,
        'total_count': paginator.count,
    }
    return render(request, 'admin_dashboard/bookings/list.html', context)


@admin_required
def booking_detail_view(request, booking_id):
    """Detailed booking breakdown with tickets, seats, attendee names, and QR code pass."""
    booking = get_object_or_404(
        Booking.objects.select_related('user', 'event__venue'),
        id=booking_id
    )
    tickets = booking.tickets.select_related('seat', 'tier').all()

    context = {
        'booking': booking,
        'tickets': tickets,
    }
    return render(request, 'admin_dashboard/bookings/detail.html', context)


@admin_required
def booking_edit_view(request, booking_id):
    """Edit booking status. Frees seats if status changes to CANCELLED or REFUNDED."""
    booking = get_object_or_404(Booking, id=booking_id)
    original_status = booking.payment_status

    if request.method == 'POST':
        form = AdminBookingForm(request.POST, instance=booking)
        if form.is_valid():
            updated_booking = form.save()

            # If booking changed to CANCELLED or REFUNDED, free up seats to AVAILABLE
            if original_status == 'PAID' and updated_booking.payment_status in ['CANCELLED', 'REFUNDED']:
                for ticket in updated_booking.tickets.all():
                    if ticket.seat and ticket.seat.status == 'BOOKED':
                        ticket.seat.status = 'AVAILABLE'
                        ticket.seat.save(update_fields=['status'])
                messages.info(request, "Seats associated with this cancelled/refunded booking have been returned to AVAILABLE inventory.")

            messages.success(request, f"Booking #{booking.booking_reference} updated successfully.")
            return redirect('admin_dashboard:booking_detail', booking_id=booking.id)
        else:
            messages.error(request, "Please correct the errors in the form.")
    else:
        form = AdminBookingForm(instance=booking)

    return render(request, 'admin_dashboard/bookings/form.html', {
        'form': form,
        'booking': booking,
        'title': f'Edit Booking: #{booking.booking_reference}'
    })


@admin_required
def booking_delete_view(request, booking_id):
    """Delete a booking and return seats to AVAILABLE."""
    booking = get_object_or_404(Booking, id=booking_id)
    if request.method == 'POST':
        ref = booking.booking_reference
        for ticket in booking.tickets.all():
            if ticket.seat and ticket.seat.status == 'BOOKED':
                ticket.seat.status = 'AVAILABLE'
                ticket.seat.save(update_fields=['status'])
        booking.delete()
        messages.success(request, f"Booking #{ref} was deleted and seats were restored to AVAILABLE.")
        return redirect('admin_dashboard:bookings_list')

    return render(request, 'admin_dashboard/bookings/confirm_delete.html', {'booking': booking})


# ==============================================================================
# REVIEWS & RATINGS MANAGEMENT CRUD
# ==============================================================================

@admin_required
def reviews_list_view(request):
    """Browse and moderate event reviews."""
    rating_filter = request.GET.get('rating', '')
    event_id = request.GET.get('event', '')
    query = request.GET.get('q', '').strip()

    reviews_qs = EventReview.objects.select_related('user', 'event').order_by('-created_at')

    if rating_filter:
        reviews_qs = reviews_qs.filter(rating=rating_filter)

    if event_id:
        reviews_qs = reviews_qs.filter(event_id=event_id)

    if query:
        reviews_qs = reviews_qs.filter(
            Q(user__username__icontains=query) |
            Q(event__title__icontains=query) |
            Q(review_text__icontains=query)
        )

    paginator = Paginator(reviews_qs, 15)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)

    events = Event.objects.all().only('id', 'title')

    context = {
        'page_obj': page_obj,
        'events': events,
        'selected_event_id': int(event_id) if event_id and event_id.isdigit() else '',
        'rating_filter': rating_filter,
        'query': query,
        'total_count': paginator.count,
    }
    return render(request, 'admin_dashboard/reviews/list.html', context)


@admin_required
def review_detail_view(request, review_id):
    """View full review content."""
    review = get_object_or_404(EventReview.objects.select_related('user', 'event'), id=review_id)
    return render(request, 'admin_dashboard/reviews/detail.html', {'review': review})


@admin_required
def review_edit_view(request, review_id):
    """Edit review rating or text."""
    review = get_object_or_404(EventReview, id=review_id)
    if request.method == 'POST':
        form = AdminReviewForm(request.POST, instance=review)
        if form.is_valid():
            form.save()
            messages.success(request, "Review updated successfully.")
            return redirect('admin_dashboard:review_detail', review_id=review.id)
        else:
            messages.error(request, "Please correct the errors in the form.")
    else:
        form = AdminReviewForm(instance=review)

    return render(request, 'admin_dashboard/reviews/form.html', {
        'form': form,
        'review': review,
        'title': f'Edit Review by {review.user.username}'
    })


@admin_required
def review_delete_view(request, review_id):
    """Delete a review."""
    review = get_object_or_404(EventReview, id=review_id)
    if request.method == 'POST':
        review.delete()
        messages.success(request, "Review was removed.")
        return redirect('admin_dashboard:reviews_list')

    return render(request, 'admin_dashboard/reviews/confirm_delete.html', {'review': review})


# ==============================================================================
# NOTIFICATIONS MANAGEMENT CRUD
# ==============================================================================

@admin_required
def notifications_list_view(request):
    """Browse platform notifications."""
    query = request.GET.get('q', '').strip()
    type_filter = request.GET.get('type', '')
    status_filter = request.GET.get('status', '')

    notifications_qs = Notification.objects.select_related('user').order_by('-created_at')

    if query:
        notifications_qs = notifications_qs.filter(
            Q(user__username__icontains=query) |
            Q(title__icontains=query) |
            Q(message__icontains=query)
        )

    if type_filter:
        notifications_qs = notifications_qs.filter(notification_type=type_filter)

    if status_filter == 'read':
        notifications_qs = notifications_qs.filter(is_read=True)
    elif status_filter == 'unread':
        notifications_qs = notifications_qs.filter(is_read=False)

    paginator = Paginator(notifications_qs, 15)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)

    context = {
        'page_obj': page_obj,
        'query': query,
        'type_filter': type_filter,
        'status_filter': status_filter,
        'total_count': paginator.count,
    }
    return render(request, 'admin_dashboard/notifications/list.html', context)


@admin_required
def notification_create_view(request):
    """Create notification (individual target or broadcast)."""
    if request.method == 'POST':
        form = AdminNotificationForm(request.POST)
        if form.is_valid():
            broadcast = form.cleaned_data.get('broadcast_all')
            title = form.cleaned_data['title']
            message_text = form.cleaned_data['message']
            n_type = form.cleaned_data['notification_type']
            link = form.cleaned_data['link']

            if broadcast:
                recipients = User.objects.filter(is_active=True)
                notifications_to_create = [
                    Notification(
                        user=u,
                        title=title,
                        message=message_text,
                        notification_type=n_type,
                        link=link
                    ) for u in recipients
                ]
                Notification.objects.bulk_create(notifications_to_create)
                messages.success(request, f"Broadcast notification sent to {len(notifications_to_create)} users.")
            else:
                user = form.cleaned_data['user']
                if not user:
                    messages.error(request, "Please select a recipient user or check 'Broadcast to all users'.")
                    return render(request, 'admin_dashboard/notifications/form.html', {'form': form, 'title': 'Create Notification'})
                Notification.objects.create(
                    user=user,
                    title=title,
                    message=message_text,
                    notification_type=n_type,
                    link=link
                )
                messages.success(request, f"Notification sent to {user.username}.")

            return redirect('admin_dashboard:notifications_list')
        else:
            messages.error(request, "Please correct the form errors.")
    else:
        form = AdminNotificationForm()

    return render(request, 'admin_dashboard/notifications/form.html', {'form': form, 'title': 'Create Notification'})


@admin_required
def notification_detail_view(request, notification_id):
    """View notification details."""
    notification = get_object_or_404(Notification.objects.select_related('user'), id=notification_id)
    return render(request, 'admin_dashboard/notifications/detail.html', {'notification': notification})


@admin_required
def notification_delete_view(request, notification_id):
    """Delete a notification."""
    notification = get_object_or_404(Notification, id=notification_id)
    if request.method == 'POST':
        notification.delete()
        messages.success(request, "Notification deleted.")
        return redirect('admin_dashboard:notifications_list')

    return render(request, 'admin_dashboard/notifications/confirm_delete.html', {'notification': notification})


# ==============================================================================
# CONTACT MESSAGES MANAGEMENT CRUD
# ==============================================================================

@admin_required
def contact_messages_list_view(request):
    """Browse and manage inquiries submitted through the Contact With Me form."""
    status_filter = request.GET.get('status', '')
    query = request.GET.get('q', '').strip()

    messages_qs = ContactMessage.objects.all().order_by('-created_at')

    if status_filter == 'read':
        messages_qs = messages_qs.filter(is_read=True)
    elif status_filter == 'unread':
        messages_qs = messages_qs.filter(is_read=False)

    if query:
        messages_qs = messages_qs.filter(
            Q(name__icontains=query) |
            Q(email__icontains=query) |
            Q(subject__icontains=query) |
            Q(message__icontains=query)
        )

    paginator = Paginator(messages_qs, 15)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)

    context = {
        'page_obj': page_obj,
        'status_filter': status_filter,
        'query': query,
        'total_count': paginator.count,
    }
    return render(request, 'admin_dashboard/contact_messages/list.html', context)


@admin_required
def contact_message_detail_view(request, message_id):
    """View inquiry details and automatically mark as read."""
    msg = get_object_or_404(ContactMessage, id=message_id)
    if not msg.is_read:
        msg.is_read = True
        msg.save(update_fields=['is_read'])

    return render(request, 'admin_dashboard/contact_messages/detail.html', {'contact_msg': msg})


@admin_required
def contact_message_toggle_read_view(request, message_id):
    """Toggle read/unread status."""
    msg = get_object_or_404(ContactMessage, id=message_id)
    msg.is_read = not msg.is_read
    msg.save(update_fields=['is_read'])
    
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return JsonResponse({'status': 'success', 'is_read': msg.is_read})
    
    status_str = "read" if msg.is_read else "unread"
    messages.success(request, f"Message from {msg.name} marked as {status_str}.")
    return redirect('admin_dashboard:contact_messages_list')


@admin_required
def contact_message_delete_view(request, message_id):
    """Delete a contact message."""
    msg = get_object_or_404(ContactMessage, id=message_id)
    if request.method == 'POST':
        sender = msg.name
        msg.delete()
        messages.success(request, f"Inquiry from '{sender}' was deleted.")
        return redirect('admin_dashboard:contact_messages_list')

    return render(request, 'admin_dashboard/contact_messages/confirm_delete.html', {'contact_msg': msg})
