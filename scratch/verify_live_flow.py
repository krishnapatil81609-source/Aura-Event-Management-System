import os
import sys
import json
import django

if sys.platform == 'win32':
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'aura_events.settings')
django.setup()




from decimal import Decimal
from django.test import Client
from django.utils import timezone
from users.models import User
from events.models import Event, Category, Venue, TicketTier
from seating.models import Seat, SeatLayout
from seating.utils import generate_default_seat_layout
from bookings.models import Booking, Ticket, BookingSeat

def run_verification():
    print("=" * 70)
    print("🚀 RUNNING END-TO-END LIVE VERIFICATION SUITE")
    print("=" * 70)

    # 1. Clean test artifacts
    Event.objects.filter(slug__in=['e2e-event-a', 'e2e-event-b']).delete()
    User.objects.filter(username__in=['e2e_user1', 'e2e_user2', 'e2e_admin', 'e2e_organizer']).delete()

    admin_user = User.objects.create_superuser(username='e2e_admin', email='e2e_admin@aura.io', password='Password123!')
    organizer = User.objects.create_user(username='e2e_organizer', email='organizer@aura.io', password='Password123!', is_organizer=True)
    user1 = User.objects.create_user(username='e2e_user1', email='user1@aura.io', password='Password123!')
    user2 = User.objects.create_user(username='e2e_user2', email='user2@aura.io', password='Password123!')

    category, _ = Category.objects.get_or_create(name='Live Concerts', slug='live-concerts')
    venue, _ = Venue.objects.get_or_create(name='Arena Silicon', city='San Jose', address='500 Tech Blvd')

    client = Client()

    # TEST 1: User creates Event A -> Status PENDING
    print("\n[Step 1] Organizer creates Event A...")
    client.force_login(organizer)
    create_resp = client.post('/organizer/events/create/', {
        'title': 'E2E Event A',
        'category': category.id,
        'venue': venue.id,
        'short_description': 'E2E Event A short description',
        'description': 'E2E Event A long description with details',
        'event_date': (timezone.now() + timezone.timedelta(days=15)).strftime('%Y-%m-%dT%H:%M'),
        'total_rows': 5,
        'seats_per_row': 10
    })
    event_a = Event.objects.filter(title='E2E Event A').first()
    assert event_a is not None, "Event A creation failed"
    assert event_a.status == 'PENDING', f"Event A status should be PENDING, got {event_a.status}"
    print(f"✅ Event A created successfully with status: {event_a.status}")

    # TEST 2: Admin approves Event A -> Status APPROVED
    print("\n[Step 2] Admin reviews and approves Event A...")
    client.force_login(admin_user)
    approve_resp = client.post(f'/dashboard/admin/events/{event_a.id}/approve/')
    event_a.refresh_from_db()
    assert event_a.status == 'APPROVED', f"Event A status should be APPROVED, got {event_a.status}"
    print(f"✅ Event A approved! Status: {event_a.status}")

    # TEST 3 & 4: Event A seat map opens -> All seats AVAILABLE (🟢 GREEN)
    print("\n[Step 3] Fetching initial seat map for Event A...")
    map_resp = client.get(f'/seating/api/event/{event_a.slug}/map/')
    assert map_resp.status_code == 200, f"Seat map API failed: {map_resp.status_code}"
    map_data = map_resp.json()
    assert len(map_data['seats']) == 50, f"Expected 50 seats, got {len(map_data['seats'])}"
    for s in map_data['seats']:
        assert s['status'] == 'AVAILABLE', f"Seat {s['code']} is {s['status']}, expected AVAILABLE"
    print(f"✅ All {len(map_data['seats'])} seats are 🟢 AVAILABLE in initial state.")

    # TEST 5 & 6: User 1 selects & books A1 -> A1 becomes BOOKED (🔴 RED) in DB
    print("\n[Step 4] User 1 selects and books seat A1 in Event A...")
    client.force_login(user1)
    seat_a1 = Seat.objects.get(event=event_a, seat_label='A1')
    book_resp = client.post(
        f'/seating/api/event/{event_a.slug}/book/',
        data=json.dumps({'seat_ids': [seat_a1.id]}),
        content_type='application/json',
        HTTP_X_REQUESTED_WITH='XMLHttpRequest'
    )
    assert book_resp.status_code == 200, f"Booking A1 failed: {book_resp.status_code} {book_resp.content}"
    seat_a1.refresh_from_db()
    assert seat_a1.status == 'BOOKED', f"Seat A1 status should be BOOKED, got {seat_a1.status}"
    print(f"✅ User 1 successfully booked A1! Booking ID: #{book_resp.json()['booking_reference']}")

    # TEST 7: User 2 opens Event A -> sees A1 is BOOKED (🔴 RED), cannot book A1
    print("\n[Step 5] User 2 opens Event A and sees A1 is BOOKED...")
    client.force_login(user2)
    u2_map_resp = client.get(f'/seating/api/event/{event_a.slug}/map/')
    u2_seats = {s['code']: s['status'] for s in u2_map_resp.json()['seats']}
    assert u2_seats['A1'] == 'BOOKED', f"User 2 should see A1 as BOOKED, got {u2_seats['A1']}"
    
    # User 2 tries to book A1 -> must be rejected with 409
    u2_book_a1 = client.post(
        f'/seating/api/event/{event_a.slug}/book/',
        data=json.dumps({'seat_ids': [seat_a1.id]}),
        content_type='application/json',
        HTTP_X_REQUESTED_WITH='XMLHttpRequest'
    )
    assert u2_book_a1.status_code == 409, f"Attempt to double-book A1 should return 409, got {u2_book_a1.status_code}"
    print("✅ Double-booking rejected cleanly by atomic transaction guard.")

    # TEST 8 & 9: User 2 books A2 -> A2 becomes BOOKED (🔴 RED)
    print("\n[Step 6] User 2 books available seat A2 in Event A...")
    seat_a2 = Seat.objects.get(event=event_a, seat_label='A2')
    u2_book_a2 = client.post(
        f'/seating/api/event/{event_a.slug}/book/',
        data=json.dumps({'seat_ids': [seat_a2.id]}),
        content_type='application/json',
        HTTP_X_REQUESTED_WITH='XMLHttpRequest'
    )
    assert u2_book_a2.status_code == 200, f"Booking A2 failed: {u2_book_a2.status_code}"
    seat_a2.refresh_from_db()
    assert seat_a2.status == 'BOOKED', f"Seat A2 status should be BOOKED, got {seat_a2.status}"
    print(f"✅ User 2 successfully booked A2! Booking ID: #{u2_book_a2.json()['booking_reference']}")

    # TEST 10: Refresh Event A -> Both A1 and A2 are BOOKED (🔴 RED)
    print("\n[Step 7] Re-fetching Event A seat map...")
    refreshed_map = client.get(f'/seating/api/event/{event_a.slug}/map/')
    refreshed_dict = {s['code']: s['status'] for s in refreshed_map.json()['seats']}
    assert refreshed_dict['A1'] == 'BOOKED'
    assert refreshed_dict['A2'] == 'BOOKED'
    assert refreshed_dict['A3'] == 'AVAILABLE'
    print("✅ SQLite database persistence verified: A1=🔴, A2=🔴, A3=🟢.")

    # TEST 11: Create Event B -> Event B A1 must be AVAILABLE (🟢 GREEN)
    print("\n[Step 8] Creating Event B and verifying independent seat map...")
    event_b = Event.objects.create(
        title='E2E Event B',
        slug='e2e-event-b',
        organizer=organizer,
        category=category,
        venue=venue,
        short_description='Event B description',
        description='Event B long details',
        event_date=timezone.now() + timezone.timedelta(days=20),
        status='APPROVED'
    )
    generate_default_seat_layout(event_b, total_rows=5, seats_per_row=10)
    seat_b_a1 = Seat.objects.get(event=event_b, seat_label='A1')
    assert seat_b_a1.status == 'AVAILABLE', f"Event B A1 should be AVAILABLE, got {seat_b_a1.status}"
    assert seat_b_a1.id != seat_a1.id, "Event B A1 must have an independent seat ID"

    b_map_resp = client.get(f'/seating/api/event/{event_b.slug}/map/')
    b_dict = {s['code']: s['status'] for s in b_map_resp.json()['seats']}
    assert b_dict['A1'] == 'AVAILABLE', f"Event B A1 should be AVAILABLE in API, got {b_dict['A1']}"
    print("✅ Independent Seat Maps verified: Event A A1 is 🔴 BOOKED, but Event B A1 is 🟢 AVAILABLE!")

    # TEST 14: Cross-event seat booking attack prevention
    print("\n[Step 9] Testing cross-event seat hijacking protection...")
    attack_resp = client.post(
        f'/seating/api/event/{event_b.slug}/book/',
        data=json.dumps({'seat_ids': [seat_a1.id]}),
        content_type='application/json',
        HTTP_X_REQUESTED_WITH='XMLHttpRequest'
    )
    assert attack_resp.status_code == 409, f"Cross-event booking attempt should be rejected with 409, got {attack_resp.status_code}"
    print("✅ Cross-event seat booking attack successfully rejected!")

    print("\n" + "=" * 70)
    print("🎉 ALL END-TO-END FLOW TESTS PASSED PERFECTLY!")
    print("=" * 70)

if __name__ == '__main__':
    run_verification()
