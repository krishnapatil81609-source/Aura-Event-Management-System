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
from seating.models import Seat, SeatLayout, SeatHold
from bookings.models import Booking, Ticket, BookingSeat

def run_tests():
    print("=" * 80)
    print("🌟 RUNNING 10 MANDATORY REQUIREMENT VERIFICATION TESTS")
    print("=" * 80)

    client = Client()

    # Setup base dependencies
    category, _ = Category.objects.get_or_create(name='Live Concerts', slug='live-concerts')
    venue, _ = Venue.objects.get_or_create(name='Arena Silicon', city='San Jose', address='500 Tech Blvd')
    
    # 0. Accounts Setup
    main_admin, _ = User.objects.get_or_create(
        username='admin',
        defaults={'email': 'admin@auraevents.io', 'is_staff': True, 'is_superuser': True, 'is_active': True}
    )
    main_admin.is_superuser = True
    main_admin.is_staff = True
    main_admin.is_active = True
    main_admin.set_password('admin123')
    main_admin.save()

    user_a, _ = User.objects.get_or_create(
        username='user_alice',
        defaults={'email': 'alice@example.com', 'is_verified': True, 'is_active': True}
    )
    user_a.set_password('Password123!')
    user_a.save()

    user_b, _ = User.objects.get_or_create(
        username='user_bob',
        defaults={'email': 'bob@example.com', 'is_verified': True, 'is_active': True}
    )
    user_b.set_password('Password123!')
    user_b.save()

    deactivated_admin, _ = User.objects.get_or_create(
        username='old_admin_account',
        defaults={'email': 'old_admin@example.com', 'is_staff': False, 'is_superuser': False, 'is_active': False}
    )
    deactivated_admin.is_superuser = False
    deactivated_admin.is_staff = False
    deactivated_admin.is_active = False
    deactivated_admin.set_password('OldPassword123!')
    deactivated_admin.save()

    # Clean up test events
    Event.objects.filter(slug__in=['test-event-alpha', 'test-event-beta', 'test-event-gamma']).delete()

    # -------------------------------------------------------------------------
    # TEST 1 — New Event: Automatic Seat Inventory & All Available/Green
    # -------------------------------------------------------------------------
    print("\n[Test 1] Creating New Event (Auto-seat layout generation)...")
    event_a = Event.objects.create(
        title='Test Event Alpha',
        slug='test-event-alpha',
        organizer=main_admin,
        category=category,
        venue=venue,
        short_description='Testing automatic layout and green seats',
        description='Full event test description',
        event_date=timezone.now() + timezone.timedelta(days=10),
        status='APPROVED'
    )
    assert hasattr(event_a, 'seat_layout'), "Event must have an automatic seat layout"
    seats_a = list(event_a.seats.all())
    assert len(seats_a) > 0, "Event must have generated seats"
    avail_count = event_a.seats.filter(status='AVAILABLE').count()
    booked_count = event_a.seats.filter(status='BOOKED').count()
    assert avail_count == len(seats_a), f"All {len(seats_a)} seats must be AVAILABLE, found {avail_count}"
    assert booked_count == 0, f"No seats should be BOOKED initially, found {booked_count}"
    
    # Check Seat Map API
    res = client.get(f'/seating/api/event/{event_a.slug}/map/')
    assert res.status_code == 200
    map_data = res.json()
    assert map_data['status'] == 'success'
    for s in map_data['seats']:
        assert s['status'] == 'AVAILABLE', f"Seat {s['code']} was expected AVAILABLE, got {s['status']}"
    print(f"✅ Test 1 Passed: Event '{event_a.title}' created with {len(seats_a)} seats, all initially AVAILABLE (Green).")

    # -------------------------------------------------------------------------
    # TEST 2 — Seat Selection: Click Green -> Becomes Selected (Blue)
    # -------------------------------------------------------------------------
    print("\n[Test 2] Seat Selection (Green -> Selected)...")
    target_seat = seats_a[0]
    client.force_login(user_a)
    hold_res = client.post(
        f'/seating/api/event/{event_a.slug}/hold/',
        data=json.dumps({'seat_ids': [target_seat.id]}),
        content_type='application/json',
        HTTP_X_REQUESTED_WITH='XMLHttpRequest'
    )
    assert hold_res.status_code == 200, f"Hold failed with {hold_res.status_code}: {hold_res.content}"
    hold_json = hold_res.json()
    assert hold_json['status'] == 'success'
    assert len(hold_json['held_seats']) == 1
    assert hold_json['held_seats'][0]['id'] == target_seat.id

    # For user_a, map API should return this seat as SELECTED
    map_res_a = client.get(f'/seating/api/event/{event_a.slug}/map/')
    seat_a_data = next(s for s in map_res_a.json()['seats'] if s['id'] == target_seat.id)
    assert seat_a_data['status'] == 'SELECTED', f"Expected SELECTED, got {seat_a_data['status']}"
    print(f"✅ Test 2 Passed: Seat {target_seat.seat_code} successfully held and marked SELECTED (Blue) for current user.")

    # -------------------------------------------------------------------------
    # TEST 3 — Deselect: Click Selected -> Returns to Available (Green)
    # -------------------------------------------------------------------------
    print("\n[Test 3] Seat Deselection (Selected -> Available)...")
    release_res = client.post(
        f'/seating/api/event/{event_a.slug}/hold/',
        data=json.dumps({'seat_ids': []}),
        content_type='application/json',
        HTTP_X_REQUESTED_WITH='XMLHttpRequest'
    )
    assert release_res.status_code == 200
    map_res_rel = client.get(f'/seating/api/event/{event_a.slug}/map/')
    seat_rel_data = next(s for s in map_res_rel.json()['seats'] if s['id'] == target_seat.id)
    assert seat_rel_data['status'] == 'AVAILABLE', f"Expected AVAILABLE after release, got {seat_rel_data['status']}"
    print(f"✅ Test 3 Passed: Seat {target_seat.seat_code} deselected and returned to AVAILABLE (Green).")

    # -------------------------------------------------------------------------
    # TEST 4 — Booking: Book Selected Seat -> Becomes Booked (Red)
    # -------------------------------------------------------------------------
    print("\n[Test 4] Seat Booking (Instant Book -> BOOKED in DB)...")
    book_res = client.post(
        f'/seating/api/event/{event_a.slug}/book/',
        data=json.dumps({'seat_ids': [target_seat.id]}),
        content_type='application/json',
        HTTP_X_REQUESTED_WITH='XMLHttpRequest'
    )
    assert book_res.status_code == 200, f"Booking failed with {book_res.status_code}: {book_res.content}"
    book_json = book_res.json()
    assert book_json['status'] == 'success'
    target_seat.refresh_from_db()
    assert target_seat.status == 'BOOKED', f"DB status should be BOOKED, got {target_seat.status}"
    assert Booking.objects.filter(booking_reference=book_json['booking_reference']).exists()
    assert Ticket.objects.filter(seat=target_seat, booking__payment_status='PAID').exists()
    print(f"✅ Test 4 Passed: Seat {target_seat.seat_code} booked successfully in database. Status is BOOKED (Red).")

    # -------------------------------------------------------------------------
    # TEST 5 — Second User: Opens same event, sees seat as RED and not selectable
    # -------------------------------------------------------------------------
    print("\n[Test 5] Second User Views Event Map...")
    client_b = Client()
    client_b.force_login(user_b)
    map_res_b = client_b.get(f'/seating/api/event/{event_a.slug}/map/')
    assert map_res_b.status_code == 200
    seat_b_data = next(s for s in map_res_b.json()['seats'] if s['id'] == target_seat.id)
    assert seat_b_data['status'] == 'BOOKED', f"Second user expected BOOKED, got {seat_b_data['status']}"
    print(f"✅ Test 5 Passed: Second user sees seat {target_seat.seat_code} as BOOKED (Red).")

    # -------------------------------------------------------------------------
    # TEST 6 — Double Booking: Attempt to book already-booked seat is rejected
    # -------------------------------------------------------------------------
    print("\n[Test 6] Double Booking Prevention (Rejection)...")
    double_book_res = client_b.post(
        f'/seating/api/event/{event_a.slug}/book/',
        data=json.dumps({'seat_ids': [target_seat.id]}),
        content_type='application/json',
        HTTP_X_REQUESTED_WITH='XMLHttpRequest'
    )
    assert double_book_res.status_code in [400, 409], f"Expected 409/400 conflict rejection, got {double_book_res.status_code}"
    err_msg = double_book_res.json().get('message', '')
    assert 'booked by another user' in err_msg or 'Please select another seat' in err_msg, f"Unexpected error message: {err_msg}"
    print(f"✅ Test 6 Passed: Double booking rejected with authoritative message: '{err_msg}'")

    # -------------------------------------------------------------------------
    # TEST 7 — Multiple Events: Event A and Event B have independent seat inventories
    # -------------------------------------------------------------------------
    print("\n[Test 7] Multiple Events Independence...")
    event_b = Event.objects.create(
        title='Test Event Beta',
        slug='test-event-beta',
        organizer=main_admin,
        category=category,
        venue=venue,
        short_description='Testing cross-event seat isolation',
        description='Event B description',
        event_date=timezone.now() + timezone.timedelta(days=15),
        status='APPROVED'
    )
    # Seat A1 on Event A is BOOKED. What is Seat A1 on Event B?
    seat_b_first = event_b.seats.first()
    assert seat_b_first.status == 'AVAILABLE', f"Event B's seat should be AVAILABLE, got {seat_b_first.status}"
    map_res_ev_b = client_b.get(f'/seating/api/event/{event_b.slug}/map/')
    seat_ev_b_first = map_res_ev_b.json()['seats'][0]
    assert seat_ev_b_first['status'] == 'AVAILABLE'
    print(f"✅ Test 7 Passed: Booking on Event A ({target_seat.seat_code}) did NOT affect Event B ({seat_b_first.seat_code}).")

    # -------------------------------------------------------------------------
    # TEST 8 — Admin: Main Superuser accesses executive dashboard & full system metrics
    # -------------------------------------------------------------------------
    print("\n[Test 8] Main Superuser Login & Dashboard Overview...")
    client_admin = Client()
    client_admin.force_login(main_admin)
    dash_res = client_admin.get('/dashboard/admin/')
    assert dash_res.status_code == 200, f"Admin dashboard returned {dash_res.status_code}"
    assert 'Executive Analytics' in dash_res.content.decode('utf-8') or 'Executive Overview' in dash_res.content.decode('utf-8')
    assert 'Total Users' in dash_res.content.decode('utf-8')
    assert 'Total Events' in dash_res.content.decode('utf-8')
    assert 'Seats Inventory' in dash_res.content.decode('utf-8')
    assert 'Event Inventory, Seat Availability & Revenue' in dash_res.content.decode('utf-8')
    print("✅ Test 8 Passed: Main Superuser has full access to executive dashboard, metrics, and inventory breakdown.")

    # -------------------------------------------------------------------------
    # TEST 9 — Other Admins: Deactivated admin accounts denied access
    # -------------------------------------------------------------------------
    print("\n[Test 9] Deactivated Admin Access Check (Denied)...")
    client_old = Client()
    # 1. Attempt login with deactivated credentials
    old_login_res = client_old.post('/admin-login/', {
        'username': 'old_admin_account',
        'password': 'OldPassword123!'
    })
    # Should stay on login page with error or 403
    assert 'Invalid administrator credentials' in str(old_login_res.content) or 'Access Restricted' in str(old_login_res.content)

    # 2. Attempt direct force login and dashboard access
    client_old.force_login(deactivated_admin)
    direct_res = client_old.get('/dashboard/admin/')
    assert direct_res.status_code in [403, 302], f"Expected 403 or 302 redirect, got {direct_res.status_code}"
    print("✅ Test 9 Passed: Deactivated admin account is strictly blocked from dashboard access.")

    # -------------------------------------------------------------------------
    # TEST 10 — Responsive UI & Template Health
    # -------------------------------------------------------------------------
    print("\n[Test 10] Responsive UI & Seatmap Viewport Verification...")
    select_res = client.get(f'/seating/event/{event_a.slug}/')
    assert select_res.status_code == 200
    page_html = select_res.content.decode('utf-8')
    assert '🟢 Available' in page_html
    assert '🔵 Selected' in page_html
    assert '🔴 Booked' in page_html
    assert 'seatmap-viewport' in page_html
    assert 'spatial-canvas-wrapper' in page_html
    assert 'btn-instant-book' in page_html
    print("✅ Test 10 Passed: Seat selection studio contains responsive viewport, legend dots, and instant booking drawer.")

    # Cleanup
    event_a.delete()
    event_b.delete()
    user_a.delete()
    user_b.delete()
    deactivated_admin.delete()

    print("\n" + "=" * 80)
    print("🏆 ALL 10 MANDATORY REQUIREMENT VERIFICATION TESTS PASSED PERFECTLY!")
    print("=" * 80)

if __name__ == '__main__':
    run_tests()
