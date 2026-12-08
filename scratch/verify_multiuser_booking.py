import os
import sys
import json
import uuid
from decimal import Decimal
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'aura_events.settings')
import django
django.setup()

from django.test import Client
from django.utils import timezone
from django.urls import reverse
from django.contrib.auth import get_user_model
from events.models import Event, Category, Venue, TicketTier
from seating.models import Seat, SeatLayout, SeatHold
from bookings.models import Booking, Ticket, BookingSeat

User = get_user_model()

def run_test():
    print("=" * 70)
    print("RUNNING MULTI-USER SEAT BOOKING VERIFICATION FLOW")
    print("=" * 70)

    # Setup Users
    user1, _ = User.objects.get_or_create(
        username='test_user_1',
        defaults={'email': 'user1_live@auraevents.io', 'first_name': 'Alice', 'last_name': 'User'}
    )
    user1.set_password('Password123!')
    user1.save()

    user2, _ = User.objects.get_or_create(
        username='test_user_2',
        defaults={'email': 'user2_live@auraevents.io', 'first_name': 'Bob', 'last_name': 'User'}
    )
    user2.set_password('Password123!')
    user2.save()

    organizer, _ = User.objects.get_or_create(
        username='test_organizer',
        defaults={'email': 'org_live@auraevents.io', 'first_name': 'Eve', 'last_name': 'Host', 'is_organizer': True}
    )
    category = Category.objects.first()
    venue = Venue.objects.first()

    # Step 1: Create a NEW event
    print("\n--- STEP 1: Creating a new event ---")
    event_slug = f"multi-user-test-{uuid.uuid4().hex[:6]}"
    event = Event.objects.create(
        title="Multi-User Symphony Showcase 2026",
        slug=event_slug,
        organizer=organizer,
        category=category,
        venue=venue,
        short_description="A high-profile live orchestral concert for concurrency testing",
        description="Full orchestra performance with spatial seat reservations.",
        event_date=timezone.now() + timezone.timedelta(days=14),
        status='APPROVED'
    )
    # The signal or auto-generator automatically creates layout and seats!
    layout = getattr(event, 'seat_layout', None)
    if not layout or layout.seats.count() == 0:
        from seating.utils import generate_default_seat_layout
        layout = generate_default_seat_layout(event, total_rows=6, seats_per_row=10)

    total_seats = layout.seats.count()
    print(f"Event created: '{event.title}' (slug: {event.slug})")
    print(f"Total seats generated: {total_seats}")
    assert total_seats > 0, "No seats generated!"

    # Clients for User 1 and User 2
    c1 = Client()
    c1.force_login(user1)

    c2 = Client()
    c2.force_login(user2)

    # Step 2: Open event as User 1 -> verify ALL seats are available
    print("\n--- STEP 2: Open event as User 1 -> verify ALL seats are AVAILABLE ---")
    resp1 = c1.get(reverse('seating:api_seat_map', kwargs={'slug': event.slug}))
    assert resp1.status_code == 200, f"Map API failed: {resp1.status_code}"
    data1 = resp1.json()
    assert data1['status'] == 'success'
    seats1 = data1['seats']
    print(f"User 1 received {len(seats1)} seats from API.")
    for s in seats1:
        assert s['status'] == 'AVAILABLE', f"Seat {s['code']} was not AVAILABLE initially! Found: {s['status']}"
    print("SUCCESS: 100% of seats are AVAILABLE for User 1 initially!")

    # Step 3: User 1 books a seat (e.g. A1)
    seat_a1 = Seat.objects.get(event=event, seat_label='A1')
    print(f"\n--- STEP 3: User 1 books seat {seat_a1.seat_code} ---")
    book_resp1 = c1.post(
        reverse('seating:api_book_seats', kwargs={'slug': event.slug}),
        data=json.dumps({'seat_ids': [seat_a1.id]}),
        content_type='application/json',
        HTTP_X_REQUESTED_WITH='XMLHttpRequest'
    )
    assert book_resp1.status_code == 200, f"Booking failed: {book_resp1.content}"
    b_data1 = book_resp1.json()
    assert b_data1['status'] == 'success'
    assert 'A1' in b_data1['seats']
    print(f"Booking confirmed for User 1! Booking Reference: #{b_data1['booking_reference']}")

    # Step 4: Refresh -> verify the booked seat is RED
    print("\n--- STEP 4: Refresh as User 1 -> verify booked seat A1 is RED / BOOKED ---")
    refresh_resp1 = c1.get(reverse('seating:api_seat_map', kwargs={'slug': event.slug}))
    ref_seats1 = {s['code']: s['status'] for s in refresh_resp1.json()['seats']}
    assert ref_seats1['A1'] == 'BOOKED', f"Seat A1 was not BOOKED after refresh! Found: {ref_seats1['A1']}"
    assert ref_seats1['A2'] == 'AVAILABLE', f"Seat A2 should remain AVAILABLE! Found: {ref_seats1['A2']}"
    print("SUCCESS: Seat A1 is BOOKED (RED) on refresh, and other seats remain AVAILABLE!")

    # Step 5: Open same event as User 2 -> verify User 1's seat is RED/unavailable & other seats available
    print("\n--- STEP 5: Open event as User 2 -> verify User 1's seat A1 is RED/BOOKED & others AVAILABLE ---")
    resp2 = c2.get(reverse('seating:api_seat_map', kwargs={'slug': event.slug}))
    assert resp2.status_code == 200
    ref_seats2 = {s['code']: s['status'] for s in resp2.json()['seats']}
    assert ref_seats2['A1'] == 'BOOKED', f"User 2 did not see A1 as BOOKED! Found: {ref_seats2['A1']}"
    assert ref_seats2['A2'] == 'AVAILABLE', f"User 2 did not see A2 as AVAILABLE! Found: {ref_seats2['A2']}"
    # Verify User 2 cannot hold or select A1
    hold_attempt = c2.post(
        reverse('seating:api_hold_seats', kwargs={'slug': event.slug}),
        data=json.dumps({'seat_ids': [seat_a1.id]}),
        content_type='application/json',
        HTTP_X_REQUESTED_WITH='XMLHttpRequest'
    )
    assert hold_attempt.status_code == 409, f"User 2 was able to hold already-booked seat A1! Status: {hold_attempt.status_code}"
    print("SUCCESS: User 2 sees A1 as RED / BOOKED, cannot select it, and sees remaining seats as AVAILABLE!")

    # Step 6: User 2 books another available seat (e.g. A2) -> verify it also becomes RED
    seat_a2 = Seat.objects.get(event=event, seat_label='A2')
    print(f"\n--- STEP 6: User 2 books available seat {seat_a2.seat_code} ---")
    book_resp2 = c2.post(
        reverse('seating:api_book_seats', kwargs={'slug': event.slug}),
        data=json.dumps({'seat_ids': [seat_a2.id]}),
        content_type='application/json',
        HTTP_X_REQUESTED_WITH='XMLHttpRequest'
    )
    assert book_resp2.status_code == 200, f"User 2 booking failed: {book_resp2.content}"
    b_data2 = book_resp2.json()
    assert b_data2['status'] == 'success'
    assert 'A2' in b_data2['seats']
    print(f"Booking confirmed for User 2! Booking Reference: #{b_data2['booking_reference']}")

    # Verify both A1 and A2 are now BOOKED (RED) in DB and API
    check_resp = c1.get(reverse('seating:api_seat_map', kwargs={'slug': event.slug}))
    both_seats = {s['code']: s['status'] for s in check_resp.json()['seats']}
    assert both_seats['A1'] == 'BOOKED', "A1 is not BOOKED"
    assert both_seats['A2'] == 'BOOKED', "A2 is not BOOKED"
    assert both_seats['A3'] == 'AVAILABLE', "A3 is not AVAILABLE"
    print("SUCCESS: Both A1 and A2 are now RED / BOOKED in the database!")

    # Step 7: Verify neither user can book an already-booked seat
    print("\n--- STEP 7: Verify conflict prevention: neither user can book an already-booked seat ---")
    # User 1 tries to book User 2's seat A2
    conflict_1 = c1.post(
        reverse('seating:api_book_seats', kwargs={'slug': event.slug}),
        data=json.dumps({'seat_ids': [seat_a2.id]}),
        content_type='application/json',
        HTTP_X_REQUESTED_WITH='XMLHttpRequest'
    )
    assert conflict_1.status_code == 409, f"User 1 was able to book A2! Status: {conflict_1.status_code}"
    print(f"User 1 trying to book A2 -> Correctly rejected with 409: {conflict_1.json()['message']}")

    # User 2 tries to book User 1's seat A1
    conflict_2 = c2.post(
        reverse('seating:api_book_seats', kwargs={'slug': event.slug}),
        data=json.dumps({'seat_ids': [seat_a1.id]}),
        content_type='application/json',
        HTTP_X_REQUESTED_WITH='XMLHttpRequest'
    )
    assert conflict_2.status_code == 409, f"User 2 was able to book A1! Status: {conflict_2.status_code}"
    print(f"User 2 trying to book A1 -> Correctly rejected with 409: {conflict_2.json()['message']}")

    print("\n" + "=" * 70)
    print("ALL 7 MULTI-USER VERIFICATION STEPS PASSED PERFECTLY!")
    print("=" * 70)

if __name__ == '__main__':
    run_test()
