import uuid
from decimal import Decimal
from django.shortcuts import render, get_object_or_404, redirect
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db import transaction
from django.db.models import Q
from django.http import HttpResponse, Http404
from django.utils import timezone
from events.models import Event, TicketTier
from seating.models import Seat, SeatHold
from users.models import Notification
from .models import Booking, Ticket, BookingSeat
from .forms import CheckoutForm
from .utils import generate_ticket_qr_code, generate_ticket_pdf

def get_session_key(request):
    if not request.session.session_key:
        request.session.save()
    return request.session.session_key


@login_required
def checkout_view(request, slug):
    """
    Finalize ticket purchase with seat hold verification and atomic transaction.
    """
    event = get_object_or_404(Event, slug=slug)
    if event.status not in ['APPROVED', 'PUBLISHED']:
        messages.error(request, "This event is not approved or open for booking.")
        return redirect('core:home')
    session_key = get_session_key(request)

    # Clean up expired holds
    if hasattr(event, 'seat_layout'):
        event.seat_layout.clean_expired_holds()

    # Find held seats for this user/session strictly on this event
    user_holds = SeatHold.objects.filter(
        seat__event=event,
        hold_until__gt=timezone.now()
    ).filter(Q(user=request.user) | Q(session_key=session_key))

    held_seats = [h.seat for h in user_holds.select_related('seat__tier', 'seat__layout')]

    # Check for general admission query params if venue doesn't have seat map
    tier_id = request.GET.get('tier')
    qty = int(request.GET.get('qty', 1)) if request.GET.get('qty') else 1

    if not held_seats and tier_id:
        tier = get_object_or_404(TicketTier, id=tier_id, event=event)
        subtotal = tier.price * qty
        items_summary = [{
            'tier': tier,
            'seat': None,
            'qty': qty,
            'price': tier.price,
            'total': subtotal
        }]
    elif held_seats:
        subtotal = sum(s.tier.price for s in held_seats)
        items_summary = [{
            'tier': s.tier,
            'seat': s,
            'qty': 1,
            'price': s.tier.price,
            'total': s.tier.price
        } for s in held_seats]
    else:
        messages.warning(request, "No seats selected. Please select your seats or ticket tier.")
        return redirect('seating:select_seats', slug=event.slug)

    service_fee = Decimal('2.50') * len(items_summary)
    total_amount = subtotal + service_fee

    if request.method == 'POST':
        form = CheckoutForm(request.POST)
        if form.is_valid():
            try:
                with transaction.atomic():
                    # Create Booking Order
                    booking = form.save(commit=False)
                    booking.user = request.user
                    booking.event = event
                    booking.total_amount = total_amount
                    booking.service_fee = service_fee
                    booking.payment_method = 'DIRECT'
                    booking.payment_status = 'PAID'
                    booking.payment_transaction_id = f"TXN_{uuid.uuid4().hex[:12].upper()}"
                    booking.save()

                    # Convert Seats & Create Tickets
                    if held_seats:
                        for s in held_seats:
                            # Re-verify seat is strictly for this event and not already booked
                            s_fresh = Seat.objects.select_for_update().get(id=s.id, event=event)
                            if s_fresh.status == 'BOOKED' or Ticket.objects.filter(seat=s_fresh, booking__payment_status='PAID').exists():
                                raise ValueError("This seat has just been booked by another user. Please select another seat.")

                            s_fresh.status = 'BOOKED'
                            s_fresh.save(update_fields=['status'])

                            # Custom attendee name per seat with fallback to primary billing name
                            seat_attendee = request.POST.get(f'attendee_name_{s.id}', '').strip() or booking.billing_name

                            # Create BookingSeat & Ticket
                            BookingSeat.objects.create(booking=booking, seat=s_fresh)

                            ticket = Ticket.objects.create(
                                booking=booking,
                                seat=s_fresh,
                                tier=s_fresh.tier,
                                attendee_name=seat_attendee,
                                price_paid=s_fresh.tier.price
                            )
                            generate_ticket_qr_code(ticket)
                            ticket.save()

                        # Release all user holds for this event
                        user_holds.delete()
                    else:
                        # General Admission Tickets
                        tier = get_object_or_404(TicketTier, id=tier_id, event=event)
                        for _ in range(qty):
                            ticket = Ticket.objects.create(
                                booking=booking,
                                seat=None,
                                tier=tier,
                                attendee_name=booking.billing_name,
                                price_paid=tier.price
                            )
                            generate_ticket_qr_code(ticket)
                            ticket.save()

                    seats_text = ", ".join([s.seat_code for s in held_seats]) if held_seats else f"General Admission (x{qty})"
                    Notification.objects.create(
                        user=request.user,
                        title=f"🎉 Booking Confirmed: {event.title}",
                        message=f"Your seats {seats_text} for {event.title} have been successfully booked. Booking ID: #{booking.booking_reference} (Total: ${booking.total_amount}).",
                        notification_type='BOOKING',
                        link=f"/bookings/confirmation/{booking.booking_reference}/"
                    )

                    messages.success(request, f"Payment Successful! Order #{booking.booking_reference} confirmed.")
                    return redirect('bookings:confirmation', reference=booking.booking_reference)

            except Exception as e:
                messages.error(request, f"Checkout failed: {str(e)}")
        else:
            messages.error(request, "Please check the payment form details.")
    else:
        initial_data = {
            'billing_name': request.user.get_full_name() or request.user.username,
            'contact_email': request.user.email,
            'contact_phone': request.user.phone,
        }
        form = CheckoutForm(initial=initial_data)

    context = {
        'event': event,
        'form': form,
        'items_summary': items_summary,
        'subtotal': subtotal,
        'service_fee': service_fee,
        'total_amount': total_amount,
    }
    return render(request, 'bookings/checkout.html', context)


@login_required
def booking_confirmation_view(request, reference):
    """Post-purchase Order Receipt and Pass Hub."""
    booking = get_object_or_404(
        Booking.objects.select_related('event', 'event__venue', 'user').prefetch_related('tickets__seat', 'tickets__tier'),
        booking_reference=reference,
        user=request.user
    )
    return render(request, 'bookings/confirmation.html', {'booking': booking})


@login_required
def my_tickets_view(request):
    """Attendee's ticket vault showing upcoming & past passes."""
    bookings = Booking.objects.filter(user=request.user, payment_status='PAID').select_related('event', 'event__venue').prefetch_related('tickets__seat', 'tickets__tier').order_by('-created_at')
    
    now = timezone.now()
    upcoming_bookings = [b for b in bookings if b.event.event_date >= now]
    past_bookings = [b for b in bookings if b.event.event_date < now]

    context = {
        'upcoming_bookings': upcoming_bookings,
        'past_bookings': past_bookings,
        'total_tickets_count': sum(b.tickets.count() for b in bookings),
    }
    return render(request, 'bookings/my_tickets.html', context)


@login_required
def ticket_detail_view(request, ticket_id):
    """High-tech digital boarding pass with live QR and verification stats."""
    ticket = get_object_or_404(
        Ticket.objects.select_related('booking', 'booking__event', 'booking__event__venue', 'seat', 'tier'),
        ticket_id=ticket_id,
        booking__user=request.user
    )

    if not ticket.qr_code_image:
        generate_ticket_qr_code(ticket)
        ticket.save()

    return render(request, 'bookings/ticket_detail.html', {'ticket': ticket})


@login_required
def download_ticket_pdf_view(request, ticket_id):
    """Generates on-the-fly binary PDF ticket file download."""
    ticket = get_object_or_404(
        Ticket.objects.select_related('booking', 'booking__event', 'booking__event__venue', 'seat', 'tier'),
        ticket_id=ticket_id
    )

    # Security check: only ticket owner or event organizer can download
    if ticket.booking.user != request.user and ticket.event.organizer != request.user and not request.user.is_staff:
        raise Http404("Ticket not found or permission denied.")

    pdf_buffer = generate_ticket_pdf(ticket)
    response = HttpResponse(pdf_buffer.getvalue(), content_type='application/pdf')
    filename = f"AURA_Ticket_{ticket.short_id}_{ticket.event.slug}.pdf"
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    return response


@login_required
def cancel_booking_view(request, reference):
    """Cancel booking and release booked seats back to inventory."""
    booking = get_object_or_404(Booking, booking_reference=reference, user=request.user)
    
    if booking.event.event_date <= timezone.now():
        messages.error(request, "Past events cannot be cancelled.")
        return redirect('bookings:confirmation', reference=booking.booking_reference)

    if booking.payment_status in ['CANCELLED', 'REFUNDED']:
        messages.info(request, "This booking has already been cancelled.")
        return redirect('bookings:my_tickets')

    with transaction.atomic():
        # Release seats
        for ticket in booking.tickets.all():
            if ticket.seat:
                ticket.seat.status = 'AVAILABLE'
                ticket.seat.save(update_fields=['status'])
        
        booking.payment_status = 'CANCELLED'
        booking.save(update_fields=['payment_status'])

        Notification.objects.create(
            user=request.user,
            title=f"Booking Cancelled #{booking.booking_reference}",
            message=f"Your booking for {booking.event.title} has been cancelled.",
            notification_type='SYSTEM'
        )

    messages.success(request, f"Booking #{booking.booking_reference} has been cancelled.")
    return redirect('bookings:my_tickets')
