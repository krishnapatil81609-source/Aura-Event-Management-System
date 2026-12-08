import json
import uuid
from decimal import Decimal
from django.shortcuts import render, get_object_or_404, redirect
from django.http import JsonResponse, Http404
from django.views.decorators.http import require_POST, require_GET
from django.contrib.auth.decorators import login_required
from django.utils import timezone
from django.db import transaction
from django.db.models import Q
from events.models import Event, TicketTier
from users.models import Notification
from bookings.models import Booking, Ticket, BookingSeat
from bookings.utils import generate_ticket_qr_code
from django.views.decorators.csrf import ensure_csrf_cookie
from .models import SeatLayout, Seat, SeatHold
from .utils import generate_default_seat_layout, recommend_best_seats

def get_or_create_session_key(request):
    if not request.session.session_key:
        request.session.save()
    return request.session.session_key


@ensure_csrf_cookie
def seat_selection_view(request, slug):
    """Full-page interactive 3D seat selection studio."""
    event = get_object_or_404(Event, slug=slug)
    if event.status not in ['APPROVED', 'PUBLISHED']:
        if not (request.user.is_authenticated and (request.user.is_staff or request.user.is_superuser or request.user == event.organizer)):
            raise Http404("Event not available for booking.")
    
    # Ensure layout and seats exist
    layout = getattr(event, 'seat_layout', None)
    if not layout or layout.seats.count() == 0:
        layout = generate_default_seat_layout(event)

    layout.clean_expired_holds()
    session_key = get_or_create_session_key(request)

    # Get active holds for this user/session
    user_holds = SeatHold.objects.filter(
        seat__event=event,
        hold_until__gt=timezone.now()
    )
    if request.user.is_authenticated:
        user_holds = user_holds.filter(Q(user=request.user) | Q(session_key=session_key))
    else:
        user_holds = user_holds.filter(session_key=session_key)

    context = {
        'event': event,
        'layout': layout,
        'tiers': event.tiers.filter(is_active=True),
        'user_held_seat_ids': list(user_holds.values_list('seat_id', flat=True)),
    }
    return render(request, 'events/seat_selection.html', context)


@require_GET
def seat_map_api(request, slug):
    """JSON API delivering spatial seat coordinates, availability, and hold metadata strictly for THIS event."""
    event = get_object_or_404(Event, slug=slug)
    if event.status not in ['APPROVED', 'PUBLISHED']:
        if not (request.user.is_authenticated and (request.user.is_staff or request.user.is_superuser or request.user == event.organizer)):
            return JsonResponse({'status': 'error', 'message': 'Event not approved.'}, status=403)

    layout = getattr(event, 'seat_layout', None)
    if not layout or layout.seats.count() == 0:
        layout = generate_default_seat_layout(event)

    layout.clean_expired_holds()
    session_key = get_or_create_session_key(request)

    # Query seats strictly for this event
    seats = Seat.objects.filter(event=event).select_related('tier').order_by('grid_row', 'grid_col')
    user_holds = SeatHold.objects.filter(
        seat__event=event,
        hold_until__gt=timezone.now()
    )
    if request.user.is_authenticated:
        user_holds = user_holds.filter(Q(user=request.user) | Q(session_key=session_key))
    else:
        user_holds = user_holds.filter(session_key=session_key)
    
    my_held_ids = set(user_holds.values_list('seat_id', flat=True))

    # All paid ticket seat IDs for this event (source of truth)
    paid_seat_ids = set(
        Ticket.objects.filter(
            booking__event=event,
            booking__payment_status='PAID'
        ).exclude(seat=None).values_list('seat_id', flat=True)
    )

    seats_data = []
    for s in seats:
        is_booked = (s.status == 'BOOKED' or s.id in paid_seat_ids)
        is_my_selection = (s.id in my_held_ids)

        if is_booked:
            if s.status != 'BOOKED':
                s.status = 'BOOKED'
                s.save(update_fields=['status'])
            seat_status = 'BOOKED'
            my_held_ids.discard(s.id)
        elif is_my_selection:
            seat_status = 'SELECTED'
        else:
            seat_status = 'AVAILABLE'

        seats_data.append({
            'id': s.id,
            'code': s.seat_code,
            'dom_id': s.dom_id,
            'event_id': event.id,
            'row': s.row_label,
            'number': s.seat_number,
            'grid_row': s.grid_row,
            'grid_col': s.grid_col,
            'tier_id': s.tier.id,
            'tier_name': s.tier.name,
            'tier_type': s.tier.tier_type,
            'price': float(s.tier.price),
            'color': s.tier.color_code,
            'status': seat_status,
            'is_accessible': s.is_accessible,
        })

    tiers_data = [{
        'id': t.id,
        'name': t.name,
        'tier_type': t.tier_type,
        'price': float(t.price),
        'color': t.color_code,
        'available': t.available_count()
    } for t in event.tiers.filter(is_active=True)]

    return JsonResponse({
        'status': 'success',
        'event': {
            'id': event.id,
            'title': event.title,
            'slug': event.slug,
            'venue': event.venue.name,
            'status': event.status,
        },
        'layout': {
            'total_rows': layout.total_rows,
            'seats_per_row': layout.seats_per_row,
            'curvature': layout.stage_curvature,
        },
        'tiers': tiers_data,
        'seats': seats_data,
        'my_held_seat_ids': list(my_held_ids),
    })


@require_POST
def hold_seats_api(request, slug):
    """Acquires temporary lock on seats for 10 minutes to proceed to checkout."""
    event = get_object_or_404(Event, slug=slug)
    if event.status not in ['APPROVED', 'PUBLISHED']:
        return JsonResponse({'status': 'error', 'message': 'Event is not open for seat booking.'}, status=400)

    layout = getattr(event, 'seat_layout', None)
    if not layout:
        return JsonResponse({'status': 'error', 'message': 'Layout not initialized'}, status=400)

    layout.clean_expired_holds()
    session_key = get_or_create_session_key(request)

    try:
        data = json.loads(request.body)
        seat_ids = data.get('seat_ids', [])
    except Exception:
        return JsonResponse({'status': 'error', 'message': 'Invalid payload'}, status=400)

    if not seat_ids:
        # Release all user holds for this event
        user_holds = SeatHold.objects.filter(seat__event=event)
        if request.user.is_authenticated:
            user_holds = user_holds.filter(Q(user=request.user) | Q(session_key=session_key))
        else:
            user_holds = user_holds.filter(session_key=session_key)
        for h in user_holds:
            s = h.seat
            if s.status == 'HELD':
                s.status = 'AVAILABLE'
                s.save(update_fields=['status'])
            h.delete()
        return JsonResponse({'status': 'success', 'held_seats': [], 'total_price': 0})

    # Validate seats belong strictly to THIS event
    seats_to_hold = list(Seat.objects.filter(event=event, id__in=seat_ids).select_related('tier'))
    if len(seats_to_hold) != len(seat_ids):
        return JsonResponse({
            'status': 'error',
            'message': 'One or more selected seats are invalid or do not belong to this event.'
        }, status=400)

    # Check if any seat is already booked or held by another user
    for s in seats_to_hold:
        if not s.is_currently_available(current_user=request.user, session_key=session_key):
            return JsonResponse({
                'status': 'error',
                'message': f"Seat {s.seat_code} is no longer available. This seat has just been booked by another user. Please select another seat."
            }, status=409)

    # Release existing holds not in new list
    user_holds = SeatHold.objects.filter(seat__event=event)
    if request.user.is_authenticated:
        user_holds = user_holds.filter(Q(user=request.user) | Q(session_key=session_key))
    else:
        user_holds = user_holds.filter(session_key=session_key)

    for h in user_holds:
        if h.seat_id not in seat_ids:
            s = h.seat
            if s.status == 'HELD':
                s.status = 'AVAILABLE'
                s.save(update_fields=['status'])
            h.delete()

    # Lock requested seats
    held_details = []
    total_price = 0.0
    for s in seats_to_hold:
        SeatHold.hold_seat(
            seat=s,
            user=request.user if request.user.is_authenticated else None,
            session_key=session_key,
            minutes=10
        )
        total_price += float(s.tier.price)
        held_details.append({
            'id': s.id,
            'code': s.seat_code,
            'tier': s.tier.name,
            'price': float(s.tier.price)
        })

    return JsonResponse({
        'status': 'success',
        'held_seats': held_details,
        'total_price': round(total_price, 2),
        'hold_expires_in_seconds': 600,
    })


@require_POST
def book_seats_api(request, slug):
    """
    Direct Atomic Real-Time Booking Engine:
    - Validates user authentication
    - Validates event approval
    - Acquires DB locks on seats via select_for_update()
    - Validates all seats belong to THIS event and are AVAILABLE
    - Atomically creates Booking, BookingSeats, and Tickets
    - Returns confirmed booking payload or error rollback
    """
    if not request.user.is_authenticated:
        return JsonResponse({
            'status': 'error',
            'auth_required': True,
            'message': 'Please log in or register to complete your seat booking.',
            'redirect_url': f"/users/login/?next=/seating/event/{slug}/"
        }, status=401)

    event = get_object_or_404(Event, slug=slug)
    if event.status not in ['APPROVED', 'PUBLISHED']:
        return JsonResponse({
            'status': 'error',
            'message': 'Booking rejected: This event is not approved or open for booking.'
        }, status=400)

    try:
        data = json.loads(request.body)
        seat_ids = data.get('seat_ids', [])
        billing_name = data.get('billing_name', '').strip() or request.user.get_display_name()
        contact_email = data.get('contact_email', '').strip() or request.user.email
        contact_phone = data.get('contact_phone', '').strip() or getattr(request.user, 'phone', '')
    except Exception:
        return JsonResponse({'status': 'error', 'message': 'Invalid booking payload.'}, status=400)

    if not seat_ids:
        return JsonResponse({'status': 'error', 'message': 'No seats were selected for booking.'}, status=400)

    session_key = get_or_create_session_key(request)

    try:
        with transaction.atomic():
            # 1. Clean expired holds
            if hasattr(event, 'seat_layout'):
                event.seat_layout.clean_expired_holds()

            # 2. Lock and fetch target seats strictly for THIS event
            locked_seats = list(
                Seat.objects.select_for_update()
                .filter(event=event, id__in=seat_ids)
                .select_related('tier')
            )

            # 3. Cross-event & existence check: count must match requested IDs
            if len(locked_seats) != len(seat_ids):
                raise ValueError("One or more selected seats do not belong to this event or are invalid.")

            # 4. Strict availability verification: ALL seats must be AVAILABLE (or held by current user)
            for s in locked_seats:
                if s.event_id != event.id:
                    raise ValueError(f"Cross-event booking rejected: Seat {s.seat_code} does not belong to {event.title}.")

                if s.status == 'BOOKED' or Ticket.objects.filter(seat=s, booking__payment_status='PAID').exists():
                    raise ValueError(f"Seat {s.seat_code} was just booked by another user. This seat has just been booked by another user. Please select another seat.")

                # Check if held by another user
                if s.status == 'HELD':
                    active_hold = s.holds.filter(hold_until__gt=timezone.now()).first()
                    if active_hold:
                        is_my_hold = (
                            (request.user.is_authenticated and active_hold.user == request.user) or
                            (active_hold.session_key == session_key)
                        )
                        if not is_my_hold:
                            raise ValueError(f"Seat {s.seat_code} was just booked by another user. This seat has just been booked by another user. Please select another seat.")

            # 5. Calculate total on the backend (never trust client-sent amounts)
            subtotal = sum(s.tier.price for s in locked_seats)
            service_fee = Decimal('2.50') * len(locked_seats)
            total_amount = subtotal + service_fee

            # 6. Create Booking Record
            booking = Booking.objects.create(
                user=request.user,
                event=event,
                total_amount=total_amount,
                service_fee=service_fee,
                payment_method='CREDIT_CARD',
                payment_status='PAID',
                payment_transaction_id=f"TXN_{uuid.uuid4().hex[:12].upper()}",
                billing_name=billing_name,
                contact_email=contact_email,
                contact_phone=contact_phone
            )

            # 7. Create BookingSeats, Tickets, and update seat statuses
            booked_seat_codes = []
            for s in locked_seats:
                s.status = 'BOOKED'
                s.save(update_fields=['status'])

                BookingSeat.objects.create(booking=booking, seat=s)

                ticket = Ticket.objects.create(
                    booking=booking,
                    seat=s,
                    tier=s.tier,
                    attendee_name=billing_name,
                    price_paid=s.tier.price
                )
                generate_ticket_qr_code(ticket)
                ticket.save()

                booked_seat_codes.append(s.seat_code)

            # 8. Release all user holds for this event
            SeatHold.objects.filter(seat__event=event).filter(
                Q(user=request.user) | Q(session_key=session_key)
            ).delete()

            # 9. In-app Notification
            seats_formatted = ", ".join(booked_seat_codes)
            Notification.objects.create(
                user=request.user,
                title=f"🎉 Booking Confirmed: {event.title}",
                message=f"Your reservation for seats {seats_formatted} at {event.title} is confirmed. Booking ID: #{booking.booking_reference} (Total: ${booking.total_amount}).",
                notification_type='BOOKING',
                link=f"/bookings/confirmation/{booking.booking_reference}/"
            )

        return JsonResponse({
            'status': 'success',
            'message': 'Booking confirmed successfully!',
            'booking_reference': booking.booking_reference,
            'event_title': event.title,
            'seats': booked_seat_codes,
            'seats_count': len(booked_seat_codes),
            'total_amount': float(booking.total_amount),
            'confirmation_url': f"/bookings/confirmation/{booking.booking_reference}/"
        })

    except ValueError as ve:
        return JsonResponse({
            'status': 'error',
            'message': str(ve)
        }, status=409)
    except Exception as e:
        return JsonResponse({
            'status': 'error',
            'message': f"Booking failed: {str(e)}"
        }, status=500)


@require_GET
def recommend_seats_api(request, slug):
    """Returns optimal contiguous seat IDs for the user."""
    event = get_object_or_404(Event, slug=slug)
    count = int(request.GET.get('count', 2))
    tier_type = request.GET.get('tier_type', None)

    recommended_ids = recommend_best_seats(event, count=count, max_tier_type=tier_type)
    return JsonResponse({
        'status': 'success',
        'recommended_seat_ids': recommended_ids
    })

