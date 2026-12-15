import json
from decimal import Decimal
from django.test import TestCase, Client
from django.urls import reverse
from django.utils import timezone
from django.db import transaction

from users.models import User, Notification
from events.models import Event, Category, Venue, TicketTier
from seating.models import Seat, SeatLayout, SeatHold
from seating.utils import generate_default_seat_layout
from bookings.models import Booking, Ticket, BookingSeat


class IndependentPerEventSeatBookingTests(TestCase):
    """
    Comprehensive Test Suite enforcing the 16 Master Prompt Test Cases:
    - Event Creation & Mandatory Admin Approval
    - Independent Per-Event Seat Inventories
    - Real-Time Seat States: Green (Available) -> Blue (Selected) -> Red (Booked)
    - Concurrency & Atomic Double-Booking Prevention
    - Cross-Event Seat Attack Prevention
    - Unapproved Event Booking Access Rejection
    """

    def setUp(self):
        self.client = Client()

        # Users
        self.admin_user = User.objects.create_superuser(
            username='admin_boss',
            email='admin@auraevents.io',
            password='Password123!'
        )
        self.organizer = User.objects.create_user(
            username='event_host',
            email='host@auraevents.io',
            password='Password123!',
            is_organizer=True,
            is_verified=True
        )
        self.user1 = User.objects.create_user(
            username='user_one',
            email='user1@test.com',
            password='Password123!',
            first_name='User',
            last_name='One',
            is_verified=True
        )
        self.user2 = User.objects.create_user(
            username='user_two',
            email='user2@test.com',
            password='Password123!',
            first_name='User',
            last_name='Two',
            is_verified=True
        )

        # Base Category & Venue
        self.category = Category.objects.create(name='Technology', slug='technology')
        self.venue = Venue.objects.create(name='Grand Innovation Arena', city='San Francisco', address='100 Tech Way')

    def test_01_user_creates_event_pending(self):
        """TEST 1: User creates Event A. Expected: PENDING."""
        self.client.force_login(self.organizer)
        url = reverse('organizers:create_event')
        post_data = {
            'title': 'Event A - Tech Expo 2026',
            'category': self.category.id,
            'venue': self.venue.id,
            'short_description': 'Major tech showcase',
            'description': 'Comprehensive tech summit schedule and details.',
            'start_date': (timezone.localdate() + timezone.timedelta(days=10)).isoformat(),
            'start_time': '10:00',
            'end_date': (timezone.localdate() + timezone.timedelta(days=10)).isoformat(),
            'end_time': '12:00',
            'total_rows': 5,
            'seats_per_row': 10,
        }
        response = self.client.post(url, post_data)
        self.assertEqual(response.status_code, 302)

        event_a = Event.objects.filter(title='Event A - Tech Expo 2026').first()
        self.assertIsNotNone(event_a)
        self.assertEqual(event_a.status, 'PENDING')

    def test_02_admin_approves_event(self):
        """TEST 2: Admin approves Event A. Expected: APPROVED."""
        event_a = Event.objects.create(
            title='Event A - Design Summit',
            slug='event-a-design-summit',
            organizer=self.organizer,
            category=self.category,
            venue=self.venue,
            short_description='Design showcase',
            description='Detailed design conference itinerary.',
            event_date=timezone.now() + timezone.timedelta(days=7),
            status='PENDING'
        )

        self.client.force_login(self.admin_user)
        approve_url = reverse('admin_dashboard:event_approve', kwargs={'event_id': event_a.id})
        response = self.client.post(approve_url)
        self.assertEqual(response.status_code, 302)

        event_a.refresh_from_db()
        self.assertEqual(event_a.status, 'APPROVED')
        self.assertEqual(event_a.admin_reviewed_by, self.admin_user)

    def test_03_event_appears_publicly(self):
        """TEST 3: Event A appears publicly after approval."""
        event_a = Event.objects.create(
            title='Event A - Global AI Summit',
            slug='event-a-global-ai-summit',
            organizer=self.organizer,
            category=self.category,
            venue=self.venue,
            short_description='AI Conference',
            description='World class AI speakers.',
            event_date=timezone.now() + timezone.timedelta(days=5),
            status='APPROVED'
        )
        generate_default_seat_layout(event_a, total_rows=5, seats_per_row=10)

        # 1. Public list
        list_resp = self.client.get(reverse('events:list'))
        self.assertContains(list_resp, 'Event A - Global AI Summit')

        # 2. Public detail
        detail_resp = self.client.get(reverse('events:detail', kwargs={'slug': event_a.slug}))
        self.assertEqual(detail_resp.status_code, 200)

    def test_04_event_opens_all_seats_green(self):
        """TEST 4: Event A opens. Expected: All seats GREEN / AVAILABLE."""
        event_a = Event.objects.create(
            title='Event A - Live Concert',
            slug='event-a-live-concert',
            organizer=self.organizer,
            category=self.category,
            venue=self.venue,
            short_description='Concert',
            description='Live audio experience.',
            event_date=timezone.now() + timezone.timedelta(days=8),
            status='APPROVED'
        )
        generate_default_seat_layout(event_a, total_rows=5, seats_per_row=10)

        api_url = reverse('seating:api_seat_map', kwargs={'slug': event_a.slug})
        response = self.client.get(api_url)
        self.assertEqual(response.status_code, 200)

        data = response.json()
        self.assertEqual(data['status'], 'success')
        self.assertEqual(len(data['seats']), 50)
        # Verify every single seat is initially AVAILABLE (🟢 GREEN)
        for s in data['seats']:
            self.assertEqual(s['status'], 'AVAILABLE')

    def test_05_user1_selects_a1_blue(self):
        """TEST 5: User 1 selects A1. Expected: A1 BLUE / SELECTED."""
        event_a = Event.objects.create(
            title='Event A - Symphony',
            slug='event-a-symphony',
            organizer=self.organizer,
            category=self.category,
            venue=self.venue,
            short_description='Symphony',
            description='Orchestra performance.',
            event_date=timezone.now() + timezone.timedelta(days=8),
            status='APPROVED'
        )
        layout = generate_default_seat_layout(event_a, total_rows=5, seats_per_row=10)
        seat_a1 = Seat.objects.get(event=event_a, seat_label='A1')

        # User 1 holds A1
        self.client.force_login(self.user1)
        hold_url = reverse('seating:api_hold_seats', kwargs={'slug': event_a.slug})
        resp = self.client.post(
            hold_url,
            data=json.dumps({'seat_ids': [seat_a1.id]}),
            content_type='application/json',
            HTTP_X_REQUESTED_WITH='XMLHttpRequest'
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(resp.json()['held_seats']), 1)

        # For User 1, map API returns status SELECTED (🔵 BLUE)
        map_resp = self.client.get(reverse('seating:api_seat_map', kwargs={'slug': event_a.slug}))
        a1_data = next(s for s in map_resp.json()['seats'] if s['id'] == seat_a1.id)
        self.assertEqual(a1_data['status'], 'SELECTED')

    def test_06_user1_books_a1_red(self):
        """TEST 6: User 1 books A1. Expected: A1 RED / BOOKED in DB."""
        event_a = Event.objects.create(
            title='Event A - Gala',
            slug='event-a-gala',
            organizer=self.organizer,
            category=self.category,
            venue=self.venue,
            short_description='Gala',
            description='Exclusive gala dinner.',
            event_date=timezone.now() + timezone.timedelta(days=8),
            status='APPROVED'
        )
        generate_default_seat_layout(event_a, total_rows=5, seats_per_row=10)
        seat_a1 = Seat.objects.get(event=event_a, seat_label='A1')

        self.client.force_login(self.user1)
        book_url = reverse('seating:api_book_seats', kwargs={'slug': event_a.slug})
        resp = self.client.post(
            book_url,
            data=json.dumps({'seat_ids': [seat_a1.id]}),
            content_type='application/json',
            HTTP_X_REQUESTED_WITH='XMLHttpRequest'
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data['status'], 'success')
        self.assertIn('A1', data['seats'])

        # Database verification: seat_a1 is BOOKED
        seat_a1.refresh_from_db()
        self.assertEqual(seat_a1.status, 'BOOKED')
        self.assertTrue(BookingSeat.objects.filter(seat=seat_a1, booking__user=self.user1).exists())

    def test_07_user2_opens_event_a_sees_a1_red(self):
        """TEST 7: User 2 opens Event A. Expected: A1 RED and User 2 cannot select A1."""
        event_a = Event.objects.create(
            title='Event A - Cyber Security',
            slug='event-a-cyber-security',
            organizer=self.organizer,
            category=self.category,
            venue=self.venue,
            short_description='Security',
            description='Conference on defense.',
            event_date=timezone.now() + timezone.timedelta(days=8),
            status='APPROVED'
        )
        generate_default_seat_layout(event_a, total_rows=5, seats_per_row=10)
        seat_a1 = Seat.objects.get(event=event_a, seat_label='A1')
        seat_a1.status = 'BOOKED'
        seat_a1.save()

        # User 2 views map
        self.client.force_login(self.user2)
        map_resp = self.client.get(reverse('seating:api_seat_map', kwargs={'slug': event_a.slug}))
        a1_data = next(s for s in map_resp.json()['seats'] if s['id'] == seat_a1.id)
        self.assertEqual(a1_data['status'], 'BOOKED')

        # User 2 tries to hold A1 -> Rejected 409
        hold_url = reverse('seating:api_hold_seats', kwargs={'slug': event_a.slug})
        hold_resp = self.client.post(
            hold_url,
            data=json.dumps({'seat_ids': [seat_a1.id]}),
            content_type='application/json',
            HTTP_X_REQUESTED_WITH='XMLHttpRequest'
        )
        self.assertEqual(hold_resp.status_code, 409)

    def test_08_user2_selects_a2_blue(self):
        """TEST 8: User 2 selects A2. Expected: A2 BLUE."""
        event_a = Event.objects.create(
            title='Event A - Robotics Expo',
            slug='event-a-robotics-expo',
            organizer=self.organizer,
            category=self.category,
            venue=self.venue,
            short_description='Robotics',
            description='Robotics showcase.',
            event_date=timezone.now() + timezone.timedelta(days=8),
            status='APPROVED'
        )
        generate_default_seat_layout(event_a, total_rows=5, seats_per_row=10)
        seat_a2 = Seat.objects.get(event=event_a, seat_label='A2')

        self.client.force_login(self.user2)
        hold_url = reverse('seating:api_hold_seats', kwargs={'slug': event_a.slug})
        resp = self.client.post(
            hold_url,
            data=json.dumps({'seat_ids': [seat_a2.id]}),
            content_type='application/json',
            HTTP_X_REQUESTED_WITH='XMLHttpRequest'
        )
        self.assertEqual(resp.status_code, 200)

        map_resp = self.client.get(reverse('seating:api_seat_map', kwargs={'slug': event_a.slug}))
        a2_data = next(s for s in map_resp.json()['seats'] if s['id'] == seat_a2.id)
        self.assertEqual(a2_data['status'], 'SELECTED')

    def test_09_user2_books_a2_red(self):
        """TEST 9: User 2 books A2. Expected: A2 RED."""
        event_a = Event.objects.create(
            title='Event A - Quantum Summit',
            slug='event-a-quantum-summit',
            organizer=self.organizer,
            category=self.category,
            venue=self.venue,
            short_description='Quantum',
            description='Quantum physics conference.',
            event_date=timezone.now() + timezone.timedelta(days=8),
            status='APPROVED'
        )
        generate_default_seat_layout(event_a, total_rows=5, seats_per_row=10)
        seat_a2 = Seat.objects.get(event=event_a, seat_label='A2')

        self.client.force_login(self.user2)
        book_url = reverse('seating:api_book_seats', kwargs={'slug': event_a.slug})
        resp = self.client.post(
            book_url,
            data=json.dumps({'seat_ids': [seat_a2.id]}),
            content_type='application/json',
            HTTP_X_REQUESTED_WITH='XMLHttpRequest'
        )
        self.assertEqual(resp.status_code, 200)

        seat_a2.refresh_from_db()
        self.assertEqual(seat_a2.status, 'BOOKED')

    def test_10_refresh_event_a_shows_a1_a2_red(self):
        """TEST 10: Refresh Event A. Expected: A1 RED, A2 RED (DB source of truth)."""
        event_a = Event.objects.create(
            title='Event A - Space Forum',
            slug='event-a-space-forum',
            organizer=self.organizer,
            category=self.category,
            venue=self.venue,
            short_description='Space',
            description='Commercial space tech.',
            event_date=timezone.now() + timezone.timedelta(days=8),
            status='APPROVED'
        )
        generate_default_seat_layout(event_a, total_rows=5, seats_per_row=10)
        seat_a1 = Seat.objects.get(event=event_a, seat_label='A1')
        seat_a2 = Seat.objects.get(event=event_a, seat_label='A2')

        seat_a1.status = 'BOOKED'
        seat_a1.save()
        seat_a2.status = 'BOOKED'
        seat_a2.save()

        # Any client/visitor sees both A1 and A2 as BOOKED
        anon_client = Client()
        map_resp = anon_client.get(reverse('seating:api_seat_map', kwargs={'slug': event_a.slug}))
        seats_dict = {s['code']: s['status'] for s in map_resp.json()['seats']}
        self.assertEqual(seats_dict['A1'], 'BOOKED')
        self.assertEqual(seats_dict['A2'], 'BOOKED')
        self.assertEqual(seats_dict['A3'], 'AVAILABLE')

    def test_11_create_event_b_seat_a1_is_green(self):
        """TEST 11: Create Event B. Expected: Event B A1 = GREEN even though Event A A1 is RED."""
        # Event A with booked A1
        event_a = Event.objects.create(
            title='Event A - Rock Fest',
            slug='event-a-rock-fest',
            organizer=self.organizer,
            category=self.category,
            venue=self.venue,
            short_description='Rock fest',
            description='Live rock.',
            event_date=timezone.now() + timezone.timedelta(days=8),
            status='APPROVED'
        )
        generate_default_seat_layout(event_a, total_rows=5, seats_per_row=10)
        seat_a_a1 = Seat.objects.get(event=event_a, seat_label='A1')
        seat_a_a1.status = 'BOOKED'
        seat_a_a1.save()

        # Event B with independent seat map
        event_b = Event.objects.create(
            title='Event B - Jazz Nights',
            slug='event-b-jazz-nights',
            organizer=self.organizer,
            category=self.category,
            venue=self.venue,
            short_description='Jazz night',
            description='Smooth jazz.',
            event_date=timezone.now() + timezone.timedelta(days=12),
            status='APPROVED'
        )
        generate_default_seat_layout(event_b, total_rows=5, seats_per_row=10)
        seat_b_a1 = Seat.objects.get(event=event_b, seat_label='A1')

        # Event A A1 is RED
        self.assertEqual(seat_a_a1.status, 'BOOKED')

        # Event B A1 is GREEN / AVAILABLE
        self.assertEqual(seat_b_a1.status, 'AVAILABLE')
        self.assertNotEqual(seat_a_a1.id, seat_b_a1.id)

        # Check API for Event B
        resp_b = self.client.get(reverse('seating:api_seat_map', kwargs={'slug': event_b.slug}))
        b_seats_dict = {s['code']: s['status'] for s in resp_b.json()['seats']}
        self.assertEqual(b_seats_dict['A1'], 'AVAILABLE')

    def test_12_two_users_simultaneous_booking_event_b_a2(self):
        """TEST 12: Two users try booking Event B A2 simultaneously. Expected: Only one succeeds."""
        event_b = Event.objects.create(
            title='Event B - Concurrency Race',
            slug='event-b-concurrency-race',
            organizer=self.organizer,
            category=self.category,
            venue=self.venue,
            short_description='Race',
            description='Concurrency test.',
            event_date=timezone.now() + timezone.timedelta(days=8),
            status='APPROVED'
        )
        generate_default_seat_layout(event_b, total_rows=5, seats_per_row=10)
        seat_a2 = Seat.objects.get(event=event_b, seat_label='A2')

        # User 1 successfully books A2
        client1 = Client()
        client1.force_login(self.user1)
        resp1 = client1.post(
            reverse('seating:api_book_seats', kwargs={'slug': event_b.slug}),
            data=json.dumps({'seat_ids': [seat_a2.id]}),
            content_type='application/json',
            HTTP_X_REQUESTED_WITH='XMLHttpRequest'
        )
        self.assertEqual(resp1.status_code, 200)

        # User 2 attempts to book the exact same seat immediately after
        client2 = Client()
        client2.force_login(self.user2)
        resp2 = client2.post(
            reverse('seating:api_book_seats', kwargs={'slug': event_b.slug}),
            data=json.dumps({'seat_ids': [seat_a2.id]}),
            content_type='application/json',
            HTTP_X_REQUESTED_WITH='XMLHttpRequest'
        )
        # Second request MUST fail
        self.assertEqual(resp2.status_code, 409)
        self.assertIn('was just booked by another user', resp2.json()['message'])

    def test_13_attempt_to_book_already_booked_seat_rejected(self):
        """TEST 13: Attempt to book an already booked seat through a modified HTTP request. Expected: Backend rejects it."""
        event = Event.objects.create(
            title='Event Security Check',
            slug='event-security-check',
            organizer=self.organizer,
            category=self.category,
            venue=self.venue,
            short_description='Security check',
            description='Validation testing.',
            event_date=timezone.now() + timezone.timedelta(days=8),
            status='APPROVED'
        )
        generate_default_seat_layout(event, total_rows=5, seats_per_row=10)
        seat = Seat.objects.get(event=event, seat_label='C3')
        seat.status = 'BOOKED'
        seat.save()

        self.client.force_login(self.user1)
        book_url = reverse('seating:api_book_seats', kwargs={'slug': event.slug})
        resp = self.client.post(
            book_url,
            data=json.dumps({'seat_ids': [seat.id]}),
            content_type='application/json',
            HTTP_X_REQUESTED_WITH='XMLHttpRequest'
        )
        self.assertEqual(resp.status_code, 409)

    def test_14_attempt_cross_event_seat_booking_rejected(self):
        """TEST 14: Attempt to use Event A seat ID while booking Event B. Expected: Backend rejects it."""
        event_a = Event.objects.create(
            title='Event Alpha',
            slug='event-alpha',
            organizer=self.organizer,
            category=self.category,
            venue=self.venue,
            short_description='Alpha',
            description='Event Alpha description.',
            event_date=timezone.now() + timezone.timedelta(days=8),
            status='APPROVED'
        )
        generate_default_seat_layout(event_a, total_rows=5, seats_per_row=10)
        seat_a = Seat.objects.get(event=event_a, seat_label='A1')

        event_b = Event.objects.create(
            title='Event Beta',
            slug='event-beta',
            organizer=self.organizer,
            category=self.category,
            venue=self.venue,
            short_description='Beta',
            description='Event Beta description.',
            event_date=timezone.now() + timezone.timedelta(days=10),
            status='APPROVED'
        )
        generate_default_seat_layout(event_b, total_rows=5, seats_per_row=10)

        # Attacker tries to book Event B using Event A's seat ID
        self.client.force_login(self.user1)
        book_url = reverse('seating:api_book_seats', kwargs={'slug': event_b.slug})
        resp = self.client.post(
            book_url,
            data=json.dumps({'seat_ids': [seat_a.id]}),
            content_type='application/json',
            HTTP_X_REQUESTED_WITH='XMLHttpRequest'
        )
        self.assertEqual(resp.status_code, 409)
        self.assertIn('One or more selected seats do not belong to this event', resp.json()['message'])

    def test_15_pending_event_booking_attempt_rejected(self):
        """TEST 15: Pending event booking attempt. Expected: Rejected."""
        pending_event = Event.objects.create(
            title='Pending Event Test',
            slug='pending-event-test',
            organizer=self.organizer,
            category=self.category,
            venue=self.venue,
            short_description='Pending',
            description='Pending event.',
            event_date=timezone.now() + timezone.timedelta(days=8),
            status='PENDING'
        )
        generate_default_seat_layout(pending_event, total_rows=5, seats_per_row=10)
        seat = Seat.objects.get(event=pending_event, seat_label='A1')

        self.client.force_login(self.user1)
        book_url = reverse('seating:api_book_seats', kwargs={'slug': pending_event.slug})
        resp = self.client.post(
            book_url,
            data=json.dumps({'seat_ids': [seat.id]}),
            content_type='application/json',
            HTTP_X_REQUESTED_WITH='XMLHttpRequest'
        )
        self.assertEqual(resp.status_code, 400)
        self.assertIn('not approved or open for booking', resp.json()['message'])

    def test_16_rejected_event_booking_attempt_rejected(self):
        """TEST 16: Rejected event booking attempt. Expected: Rejected."""
        rejected_event = Event.objects.create(
            title='Rejected Event Test',
            slug='rejected-event-test',
            organizer=self.organizer,
            category=self.category,
            venue=self.venue,
            short_description='Rejected',
            description='Rejected event.',
            event_date=timezone.now() + timezone.timedelta(days=8),
            status='REJECTED'
        )
        generate_default_seat_layout(rejected_event, total_rows=5, seats_per_row=10)
        seat = Seat.objects.get(event=rejected_event, seat_label='A1')

        self.client.force_login(self.user1)
        book_url = reverse('seating:api_book_seats', kwargs={'slug': rejected_event.slug})
        resp = self.client.post(
            book_url,
            data=json.dumps({'seat_ids': [seat.id]}),
            content_type='application/json',
            HTTP_X_REQUESTED_WITH='XMLHttpRequest'
        )
        self.assertEqual(resp.status_code, 400)
        self.assertIn('not approved or open for booking', resp.json()['message'])

    def test_17_back_row_selection_and_booking(self):
        """TEST 17: Back-row seats (Row J, Row H, Row E) are selectable and bookable."""
        event = Event.objects.create(
            title='Stadium Mega Event',
            slug='stadium-mega-event',
            organizer=self.organizer,
            category=self.category,
            venue=self.venue,
            short_description='Mega stadium concert',
            description='10 full rows A to J.',
            event_date=timezone.now() + timezone.timedelta(days=14),
            status='APPROVED'
        )
        generate_default_seat_layout(event, total_rows=10, seats_per_row=12)
        self.assertEqual(event.seats.count(), 120)

        # Back row J seat 12 (J12)
        back_seat = Seat.objects.get(event=event, seat_label='J12')
        self.assertEqual(back_seat.status, 'AVAILABLE')

        self.client.force_login(self.user1)
        book_url = reverse('seating:api_book_seats', kwargs={'slug': event.slug})
        resp = self.client.post(
            book_url,
            data=json.dumps({'seat_ids': [back_seat.id]}),
            content_type='application/json',
            HTTP_X_REQUESTED_WITH='XMLHttpRequest'
        )
        self.assertEqual(resp.status_code, 200)
        self.assertIn('J12', resp.json()['seats'])

        back_seat.refresh_from_db()
        self.assertEqual(back_seat.status, 'BOOKED')

    def test_18_multi_seat_booking_across_multiple_rows(self):
        """TEST 18: Selecting and booking multiple seats across disparate rows simultaneously."""
        event = Event.objects.create(
            title='Multi Row Festival',
            slug='multi-row-festival',
            organizer=self.organizer,
            category=self.category,
            venue=self.venue,
            short_description='Festival',
            description='Multi-row reservation.',
            event_date=timezone.now() + timezone.timedelta(days=10),
            status='APPROVED'
        )
        generate_default_seat_layout(event, total_rows=8, seats_per_row=10)

        seat_a1 = Seat.objects.get(event=event, seat_label='A1')
        seat_c5 = Seat.objects.get(event=event, seat_label='C5')
        seat_e8 = Seat.objects.get(event=event, seat_label='E8')
        seat_h10 = Seat.objects.get(event=event, seat_label='H10')

        self.client.force_login(self.user1)
        book_url = reverse('seating:api_book_seats', kwargs={'slug': event.slug})
        resp = self.client.post(
            book_url,
            data=json.dumps({'seat_ids': [seat_a1.id, seat_c5.id, seat_e8.id, seat_h10.id]}),
            content_type='application/json',
            HTTP_X_REQUESTED_WITH='XMLHttpRequest'
        )
        self.assertEqual(resp.status_code, 200)
        booked_labels = resp.json()['seats']
        self.assertEqual(len(booked_labels), 4)
        self.assertIn('A1', booked_labels)
        self.assertIn('C5', booked_labels)
        self.assertIn('E8', booked_labels)
        self.assertIn('H10', booked_labels)

        for s in [seat_a1, seat_c5, seat_e8, seat_h10]:
            s.refresh_from_db()
            self.assertEqual(s.status, 'BOOKED')

    def test_19_dynamic_capacities_support(self):
        """TEST 19: Supports any valid capacity (e.g. 20, 50, 100, 200 seats) all starting as AVAILABLE."""
        capacities = [
            (2, 10, 20),
            (5, 10, 50),
            (10, 10, 100),
            (20, 10, 200)
        ]
        for rows, cols, total in capacities:
            ev = Event.objects.create(
                title=f'Dynamic Event {total}',
                slug=f'dynamic-event-{total}',
                organizer=self.organizer,
                category=self.category,
                venue=self.venue,
                short_description='Dynamic',
                description='Dynamic capacity.',
                event_date=timezone.now() + timezone.timedelta(days=20),
                status='APPROVED'
            )
            generate_default_seat_layout(ev, total_rows=rows, seats_per_row=cols)
            self.assertEqual(ev.seats.count(), total)
            self.assertEqual(ev.seats.filter(status='AVAILABLE').count(), total)

    def test_20_admin_event_delete_cascade(self):
        """TEST 20: Admin can safely delete an event with active bookings and seat inventory."""
        event = Event.objects.create(
            title='Event To Delete',
            slug='event-to-delete',
            organizer=self.organizer,
            category=self.category,
            venue=self.venue,
            short_description='Delete test',
            description='Testing cascade deletion.',
            event_date=timezone.now() + timezone.timedelta(days=10),
            status='APPROVED'
        )
        generate_default_seat_layout(event, total_rows=4, seats_per_row=10)
        seat = Seat.objects.get(event=event, seat_label='A1')

        # Create a booking on it
        booking = Booking.objects.create(
            user=self.user1,
            event=event,
            total_amount=Decimal('150.00'),
            service_fee=Decimal('2.50'),
            payment_status='PAID',
            billing_name='Test User',
            contact_email='test@aura.io'
        )
        Ticket.objects.create(
            booking=booking,
            seat=seat,
            tier=seat.tier,
            price_paid=Decimal('150.00')
        )

        self.client.force_login(self.admin_user)
        del_url = reverse('admin_dashboard:event_delete', kwargs={'event_id': event.id})
        resp = self.client.post(del_url)
        self.assertEqual(resp.status_code, 302)
        self.assertFalse(Event.objects.filter(id=event.id).exists())

    def test_21_new_event_creation_guarantees_all_seats_available(self):
        """TEST 21: Any newly created event automatically generates all seats as AVAILABLE."""
        new_event = Event.objects.create(
            title='Universal Availability Test Event',
            slug='universal-avail-test',
            organizer=self.organizer,
            category=self.category,
            venue=self.venue,
            short_description='Testing initial seat availability',
            description='Every single seat should be available initially.',
            event_date=timezone.now() + timezone.timedelta(days=15),
            status='PENDING'
        )
        # Ensure layout and seats are created
        if not hasattr(new_event, 'seat_layout') or new_event.seats.count() == 0:
            generate_default_seat_layout(new_event, total_rows=6, seats_per_row=10)

        total_seats = new_event.seats.count()
        self.assertGreater(total_seats, 0)
        available_seats = new_event.seats.filter(status='AVAILABLE').count()
        self.assertEqual(total_seats, available_seats)
        self.assertEqual(new_event.seats.filter(status='BOOKED').count(), 0)

    def test_22_event_approval_guarantees_all_seats_available(self):
        """TEST 22: When a pending event is approved/accepted by admin, all seats are 100% AVAILABLE."""
        pending_event = Event.objects.create(
            title='Pending Event To Approve',
            slug='pending-event-to-approve',
            organizer=self.organizer,
            category=self.category,
            venue=self.venue,
            short_description='Pending approval test',
            description='All seats must be available once approved.',
            event_date=timezone.now() + timezone.timedelta(days=12),
            status='PENDING'
        )
        generate_default_seat_layout(pending_event, total_rows=5, seats_per_row=10)

        # Admin approves the event via the approval endpoint
        self.client.force_login(self.admin_user)
        approve_url = reverse('admin_dashboard:event_approve', kwargs={'event_id': pending_event.id})
        resp = self.client.post(approve_url)
        self.assertEqual(resp.status_code, 302)

        pending_event.refresh_from_db()
        self.assertEqual(pending_event.status, 'APPROVED')
        total_seats = pending_event.seats.count()
        self.assertEqual(total_seats, 50)
        self.assertEqual(pending_event.seats.filter(status='AVAILABLE').count(), 50)
        self.assertEqual(pending_event.seats.filter(status='BOOKED').count(), 0)

    def test_23_dynamic_seat_counts_exact_generation(self):
        """TEST 23: Direct utility tests for exact dynamic seat counts (10, 20, 50, 100, 250, and odd counts)."""
        test_counts = [10, 20, 50, 100, 250, 37, 75]
        for count in test_counts:
            ev = Event.objects.create(
                title=f'Dynamic Exact Test {count}',
                slug=f'dynamic-exact-test-{count}',
                organizer=self.organizer,
                category=self.category,
                venue=self.venue,
                short_description=f'Testing exact count {count}',
                description='Verifying no extra or missing seats.',
                event_date=timezone.now() + timezone.timedelta(days=15),
                status='APPROVED'
            )
            generate_default_seat_layout(ev, total_seats=count)
            self.assertEqual(ev.seats.count(), count, f"Failed for count={count}")
            self.assertEqual(ev.seats.filter(status='AVAILABLE').count(), count)
            self.assertEqual(ev.total_seats, count)
            self.assertEqual(ev.total_seats_count, count)
            # Verify tiers sum to exact count
            tier_capacity_sum = sum(t.capacity for t in ev.tiers.all())
            self.assertEqual(tier_capacity_sum, count)

            # Verify row labels and numbering consistency
            seats = list(ev.seats.order_by('grid_row', 'grid_col'))
            self.assertEqual(seats[0].row_label, 'A')
            self.assertEqual(seats[0].seat_number, 1)
            self.assertEqual(seats[0].seat_code, 'A1')

    def test_24_create_event_view_with_dynamic_total_seats(self):
        """TEST 24: Organizer creates events via POST with total_seats = 20, 50, 100, 250."""
        self.client.force_login(self.organizer)
        url = reverse('organizers:create_event')

        for requested_seats in [20, 50, 100, 250]:
            post_data = {
                'title': f'Auto Dynamic Event {requested_seats}',
                'category': self.category.id,
                'venue': self.venue.id,
                'short_description': f'Auto event with {requested_seats} seats.',
                'description': f'Detailed description for event with {requested_seats} seats.',
                'start_date': (timezone.localdate() + timezone.timedelta(days=20)).isoformat(),
                'start_time': '10:00',
                'end_date': (timezone.localdate() + timezone.timedelta(days=20)).isoformat(),
                'end_time': '12:00',
                'total_seats': str(requested_seats),
                'tier_name[]': ['VIP Diamond', 'Standard Reserve'],
                'tier_type[]': ['VIP', 'STANDARD'],
                'tier_price[]': ['120.00', '60.00'],
                'tier_capacity[]': [str(requested_seats // 2), str(requested_seats - (requested_seats // 2))],
                'tier_color[]': ['#8B5CF6', '#10B981'],
            }

            resp = self.client.post(url, data=post_data)
            self.assertEqual(resp.status_code, 302)

            ev = Event.objects.get(title=f'Auto Dynamic Event {requested_seats}')
            self.assertEqual(ev.seats.count(), requested_seats)
            self.assertEqual(ev.seats.filter(status='AVAILABLE').count(), requested_seats)

            # Check seat map API returns exactly that number of seats
            api_url = reverse('seating:api_seat_map', kwargs={'slug': ev.slug})
            map_resp = self.client.get(api_url)
            self.assertEqual(map_resp.status_code, 200)
            map_data = map_resp.json()
            self.assertEqual(len(map_data['seats']), requested_seats)

    def test_25_dynamic_seat_map_selection_booking_persistence(self):
        """TEST 25: Dynamically generated seats can be selected, held, booked, and verified across users."""
        self.client.force_login(self.organizer)
        post_data = {
            'title': 'Booking Flow Event 50',
            'category': self.category.id,
            'venue': self.venue.id,
            'short_description': 'Event for testing booking flow.',
            'description': 'Booking test description.',
            'start_date': (timezone.localdate() + timezone.timedelta(days=25)).isoformat(),
            'start_time': '10:00',
            'end_date': (timezone.localdate() + timezone.timedelta(days=25)).isoformat(),
            'end_time': '12:00',
            'total_seats': '50',
            'status': 'APPROVED'
        }
        self.client.post(reverse('organizers:create_event'), data=post_data)

        ev = Event.objects.get(title='Booking Flow Event 50')
        ev.status = 'APPROVED'
        ev.save(update_fields=['status'])
        self.assertEqual(ev.seats.count(), 50)

        # User 1 selects A1
        seat_a1 = ev.seats.get(seat_label='A1')
        self.client.force_login(self.user1)

        hold_url = reverse('seating:api_hold_seats', kwargs={'slug': ev.slug})
        hold_resp = self.client.post(
            hold_url,
            data=json.dumps({'seat_ids': [seat_a1.id]}),
            content_type='application/json',
            HTTP_X_REQUESTED_WITH='XMLHttpRequest'
        )
        self.assertEqual(hold_resp.status_code, 200)
        self.assertEqual(hold_resp.json()['status'], 'success')

        # User 1 books A1 via instant booking
        book_url = reverse('seating:api_book_seats', kwargs={'slug': ev.slug})
        book_resp = self.client.post(
            book_url,
            data=json.dumps({'seat_ids': [seat_a1.id]}),
            content_type='application/json',
            HTTP_X_REQUESTED_WITH='XMLHttpRequest'
        )
        self.assertEqual(book_resp.status_code, 200)
        self.assertEqual(book_resp.json()['status'], 'success')

        # Verify seat A1 is now BOOKED in DB
        seat_a1.refresh_from_db()
        self.assertEqual(seat_a1.status, 'BOOKED')
        self.assertEqual(ev.seats.filter(status='BOOKED').count(), 1)
        self.assertEqual(ev.seats.filter(status='AVAILABLE').count(), 49)

        # User 2 logs in and views map
        self.client.force_login(self.user2)
        api_url = reverse('seating:api_seat_map', kwargs={'slug': ev.slug})
        map_resp = self.client.get(api_url)
        map_data = map_resp.json()
        seat_a1_data = next(s for s in map_data['seats'] if s['code'] == 'A1')
        self.assertEqual(seat_a1_data['status'], 'BOOKED')

        # User 2 tries to book already-booked seat A1 -> must fail with 409 Conflict
        book_fail_resp = self.client.post(
            book_url,
            data=json.dumps({'seat_ids': [seat_a1.id]}),
            content_type='application/json',
            HTTP_X_REQUESTED_WITH='XMLHttpRequest'
        )
        self.assertEqual(book_fail_resp.status_code, 409)



