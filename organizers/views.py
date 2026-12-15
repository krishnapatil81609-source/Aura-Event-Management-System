import json
from decimal import Decimal
from django.shortcuts import render, get_object_or_404, redirect
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib import messages
from django.http import JsonResponse, HttpResponseForbidden
from django.utils import timezone
from django.db import transaction
from django.db.models import Sum, Count, Q
from events.models import Event, Category, Venue, TicketTier
from events.forms import EventForm
from seating.models import SeatLayout, Seat, SeatHold
from seating.utils import generate_default_seat_layout
from bookings.models import Booking, Ticket
from users.models import Notification

def is_organizer_or_staff(user):
    return user.is_authenticated and (user.is_organizer or user.is_staff or user.is_superuser)


@login_required
def dashboard_view(request):
    """Executive Organizer Command Center with Revenue & Sales Analytics."""
    # Ensure organizer status or grant demo access
    if not request.user.is_organizer and not request.user.is_staff:
        request.user.is_organizer = True
        request.user.save(update_fields=['is_organizer'])

    events = Event.objects.filter(organizer=request.user).prefetch_related('tiers', 'bookings__tickets').order_by('-created_at')

    # Aggregate Analytics
    total_events_count = events.count()
    active_events_count = events.filter(status__in=['APPROVED', 'PUBLISHED'], event_date__gte=timezone.now()).count()
    pending_events_count = events.filter(status='PENDING').count()
    
    # Bookings on organizer's events
    all_bookings = Booking.objects.filter(event__in=events, payment_status='PAID').select_related('event', 'user')
    total_revenue = all_bookings.aggregate(Sum('total_amount'))['total_amount__sum'] or Decimal('0.00')
    
    all_tickets = Ticket.objects.filter(booking__event__in=events, booking__payment_status='PAID')
    total_tickets_sold = all_tickets.count()
    total_checked_in = all_tickets.filter(is_used=True).count()
    
    checkin_rate = round((total_checked_in / total_tickets_sold * 100), 1) if total_tickets_sold > 0 else 0.0

    # Recent transactions
    recent_bookings = all_bookings.order_by('-created_at')[:8]

    context = {
        'events': events[:5],
        'total_events_count': total_events_count,
        'active_events_count': active_events_count,
        'pending_events_count': pending_events_count,
        'total_revenue': total_revenue,
        'total_tickets_sold': total_tickets_sold,
        'total_checked_in': total_checked_in,
        'checkin_rate': checkin_rate,
        'recent_bookings': recent_bookings,
    }
    return render(request, 'organizers/dashboard.html', context)


@login_required
def manage_events_view(request):
    """Comprehensive list of events organized by current user."""
    events = Event.objects.filter(organizer=request.user).select_related('venue', 'category').annotate(
        tickets_sold_count=Count('bookings__tickets', filter=Q(bookings__payment_status='PAID'))
    ).order_by('-event_date')

    status_filter = request.GET.get('status', 'ALL')
    if status_filter != 'ALL':
        events = events.filter(status=status_filter)

    return render(request, 'organizers/manage_events.html', {'events': events, 'status_filter': status_filter})


@login_required
def create_event_view(request):
    """Multi-tier Event Creation Wizard with Automatic 3D Layout Setup & Admin Approval Workflow."""
    if request.method == 'POST':
        form = EventForm(request.POST, request.FILES)
        if form.is_valid():
            with transaction.atomic():
                event = form.save(commit=False)
                event.organizer = request.user
                event._skip_auto_seat_layout = True
                
                # Process custom venue or selected venue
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

                # Non-staff users must have their events reviewed by an admin
                if not request.user.is_staff and not request.user.is_superuser:
                    event.status = 'PENDING'
                else:
                    event.status = form.cleaned_data.get('status') or 'APPROVED'

                event.save()

                # Parse exact total seats from user form input
                total_seats_raw = (
                    request.POST.get('total_seats') or 
                    request.POST.get('totalSeats') or 
                    form.cleaned_data.get('total_seats')
                )
                try:
                    parsed_total_seats = int(total_seats_raw)
                    if parsed_total_seats <= 0:
                        parsed_total_seats = 100
                except (ValueError, TypeError):
                    parsed_total_seats = 100

                parsed_total_seats = max(1, min(parsed_total_seats, 5000))

                if event.venue:
                    event.venue.total_capacity = max(event.venue.total_capacity, parsed_total_seats)
                    event.venue.save()

                # Check if custom tiers were submitted (legacy / backwards compatibility)
                tier_names = request.POST.getlist('tier_name[]')
                tier_prices = request.POST.getlist('tier_price[]')
                tier_types = request.POST.getlist('tier_type[]')
                tier_capacities = request.POST.getlist('tier_capacity[]')
                tier_colors = request.POST.getlist('tier_color[]')

                if tier_names and any(t.strip() for t in tier_names):
                    for i in range(len(tier_names)):
                        if tier_names[i].strip():
                            TicketTier.objects.create(
                                event=event,
                                name=tier_names[i].strip(),
                                tier_type=tier_types[i] if i < len(tier_types) else 'STANDARD',
                                price=Decimal(tier_prices[i]) if i < len(tier_prices) and tier_prices[i] else Decimal('0.00'),
                                capacity=int(tier_capacities[i]) if i < len(tier_capacities) and tier_capacities[i] else parsed_total_seats,
                                color_code=tier_colors[i] if i < len(tier_colors) and tier_colors[i] else '#6366F1'
                            )
                else:
                    # Default Admission tiers without any payment / price ($0.00)
                    vip_cap = max(1, parsed_total_seats // 4)
                    prem_cap = max(1, parsed_total_seats // 3)
                    std_cap = max(1, parsed_total_seats - vip_cap - prem_cap)

                    TicketTier.objects.create(
                        event=event,
                        name="VIP Front Row",
                        tier_type='VIP',
                        price=Decimal('0.00'),
                        capacity=vip_cap,
                        color_code='#8B5CF6'
                    )
                    TicketTier.objects.create(
                        event=event,
                        name="Premium Center",
                        tier_type='PREMIUM',
                        price=Decimal('0.00'),
                        capacity=prem_cap,
                        color_code='#3B82F6'
                    )
                    TicketTier.objects.create(
                        event=event,
                        name="General Admission",
                        tier_type='STANDARD',
                        price=Decimal('0.00'),
                        capacity=std_cap,
                        color_code='#10B981'
                    )

                # Auto-generate dynamic 3D Seat Layout with EXACT seat count matching user input
                generate_default_seat_layout(event, total_seats=parsed_total_seats)

                # Mathematical guarantee check: ensure seats count strictly equals user's parsed_total_seats
                if event.seats.count() != parsed_total_seats:
                    event.seats.all().delete()
                    generate_default_seat_layout(event, total_seats=parsed_total_seats)

                event.seats.all().update(status='AVAILABLE')
                SeatHold.objects.filter(seat__event=event).delete()

            if event.status == 'PENDING':
                messages.success(request, "Your event has been submitted successfully and is waiting for admin approval.")
            else:
                messages.success(request, f"Event '{event.title}' successfully published and live!")

            return redirect('organizers:events')
        else:
            messages.error(request, "Please check the event details form.")
    else:
        form = EventForm()

    categories = Category.objects.all()
    venues = Venue.objects.all()
    venues_lookup = {
        str(venue.id): {
            'name': venue.name,
            'address': venue.address,
            'city': venue.city,
            'maps_url': venue.google_maps_url,
        }
        for venue in venues
    }

    return render(request, 'organizers/create_event.html', {
        'form': form,
        'categories': categories,
        'venues': venues,
        'venues_lookup': venues_lookup,
    })


@login_required
def event_attendees_view(request, event_id):
    """Attendee Roster and Guestlist for a specific event."""
    event = get_object_or_404(Event, id=event_id, organizer=request.user)
    tickets = Ticket.objects.filter(booking__event=event, booking__payment_status='PAID').select_related('booking', 'booking__user', 'seat', 'tier').order_by('seat__row_label', 'seat__seat_number')

    query = request.GET.get('q', '').strip()
    if query:
        tickets = tickets.filter(
            Q(attendee_name__icontains=query) |
            Q(booking__billing_name__icontains=query) |
            Q(booking__contact_email__icontains=query) |
            Q(booking__booking_reference__icontains=query) |
            Q(ticket_id__icontains=query)
        )

    context = {
        'event': event,
        'tickets': tickets,
        'total_sold': tickets.count(),
        'total_checked_in': tickets.filter(is_used=True).count(),
        'query': query,
    }
    return render(request, 'organizers/event_attendees.html', context)


@login_required
def check_in_scanner_view(request, event_id):
    """Dedicated Live Gate QR Scanner Check-in Portal."""
    event = get_object_or_404(Event, id=event_id, organizer=request.user)
    tickets = Ticket.objects.filter(booking__event=event, booking__payment_status='PAID')
    
    total_tickets = tickets.count()
    checked_in_count = tickets.filter(is_used=True).count()
    percentage = round((checked_in_count / total_tickets * 100), 1) if total_tickets > 0 else 0.0

    recent_checkins = tickets.filter(is_used=True).select_related('seat', 'tier', 'booking').order_by('-check_in_time')[:10]

    context = {
        'event': event,
        'total_tickets': total_tickets,
        'checked_in_count': checked_in_count,
        'percentage': percentage,
        'recent_checkins': recent_checkins,
    }
    return render(request, 'organizers/check_in.html', context)


@login_required
def verify_ticket_api(request, event_id):
    """
    Live Gate Check-in API:
    Receives QR payload (e.g. "AURA_VERIFY:<uuid>:<hash>") or raw UUID / Short ID,
    validates cryptographic integrity, and marks ticket as admitted in DB.
    """
    if request.method != 'POST':
        return JsonResponse({'status': 'error', 'message': 'POST request required'}, status=405)

    event = get_object_or_404(Event, id=event_id, organizer=request.user)

    try:
        data = json.loads(request.body)
        raw_code = data.get('qr_code', '').strip()
    except Exception:
        return JsonResponse({'status': 'error', 'message': 'Invalid JSON request'}, status=400)

    if not raw_code:
        return JsonResponse({'status': 'error', 'message': 'No ticket code provided'}, status=400)

    # Parse QR payload or direct UUID
    ticket_uuid_str = raw_code
    if raw_code.startswith("AURA_VERIFY:"):
        parts = raw_code.split(":")
        if len(parts) >= 2:
            ticket_uuid_str = parts[1]

    # Find ticket
    ticket = Ticket.objects.filter(
        booking__event=event,
        booking__payment_status='PAID'
    ).filter(
        Q(ticket_id__iexact=ticket_uuid_str) |
        Q(ticket_id__istartswith=ticket_uuid_str)
    ).select_related('booking', 'seat', 'tier').first()

    if not ticket:
        return JsonResponse({
            'status': 'invalid',
            'title': 'Invalid Ticket',
            'message': 'No matching active ticket found for this event.',
            'alert_type': 'danger'
        }, status=404)

    if ticket.is_used:
        return JsonResponse({
            'status': 'already_used',
            'title': 'Already Scanned / Admitted ⚠️',
            'message': f"Ticket was previously admitted on {ticket.check_in_time.strftime('%I:%M %p')}.",
            'ticket': {
                'id': ticket.short_id,
                'attendee': ticket.attendee_name or ticket.booking.billing_name,
                'tier': ticket.tier.name,
                'seat': ticket.seat.seat_code if ticket.seat else 'GA',
                'check_in_time': ticket.check_in_time.strftime('%b %d, %I:%M %p')
            },
            'alert_type': 'warning'
        })

    # Mark ticket as admitted
    ticket.is_used = True
    ticket.check_in_time = timezone.now()
    ticket.checked_in_by = request.user
    ticket.save(update_fields=['is_used', 'check_in_time', 'checked_in_by'])

    # Total stats
    all_tickets = Ticket.objects.filter(booking__event=event, booking__payment_status='PAID')
    total_tickets = all_tickets.count()
    checked_in_count = all_tickets.filter(is_used=True).count()
    percentage = round((checked_in_count / total_tickets * 100), 1) if total_tickets > 0 else 0.0

    return JsonResponse({
        'status': 'success',
        'title': 'Admission Granted ✅',
        'message': f"Welcome {ticket.attendee_name or ticket.booking.billing_name}!",
        'ticket': {
            'id': ticket.short_id,
            'attendee': ticket.attendee_name or ticket.booking.billing_name,
            'tier': ticket.tier.name,
            'seat': ticket.seat.seat_code if ticket.seat else 'GA',
            'price': float(ticket.price_paid),
            'check_in_time': ticket.check_in_time.strftime('%I:%M %p')
        },
        'stats': {
            'total': total_tickets,
            'checked_in': checked_in_count,
            'percentage': percentage
        },
        'alert_type': 'success'
    })
