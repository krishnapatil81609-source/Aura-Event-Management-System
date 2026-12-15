from decimal import Decimal
from django.test import TestCase, Client
from django.urls import reverse
from django.utils import timezone
from django.db import transaction

from users.models import User, Notification
from events.models import Event, Category, Venue, TicketTier, EventReview
from seating.models import Seat, SeatLayout, SeatHold
from seating.utils import generate_default_seat_layout
from bookings.models import Booking, Ticket
from core.models import ContactMessage

class AdminDashboardAndApprovalTests(TestCase):
    def setUp(self):
        self.client = Client()
        
        # Staff Administrator
        self.admin_user = User.objects.create_superuser(
            username='executive_admin',
            email='admin@auraevents.io',
            password='AdminPassword123!'
        )

        # Regular Organizer
        self.organizer_user = User.objects.create_user(
            username='event_organizer',
            email='organizer@example.com',
            password='UserPassword123!',
            is_organizer=True,
            is_verified=True
        )

        # Regular Attendee
        self.attendee_user = User.objects.create_user(
            username='regular_attendee',
            email='attendee@example.com',
            password='UserPassword123!',
            is_verified=True
        )

        # Setup Category & Venue
        self.category = Category.objects.create(name='Concerts', slug='concerts')
        self.venue = Venue.objects.create(name='AURA Arena', city='New York', address='100 Broadway')

        # Approved Event
        self.approved_event = Event.objects.create(
            title='Cyberpunk Symphony 2026',
            slug='cyberpunk-symphony-2026',
            organizer=self.organizer_user,
            category=self.category,
            venue=self.venue,
            short_description='Futuristic orchestra live',
            description='Full concert experience with spatial acoustics',
            event_date=timezone.now() + timezone.timedelta(days=10),
            status='APPROVED'
        )
        self.tier = TicketTier.objects.create(
            event=self.approved_event,
            name='VIP Diamond',
            tier_type='VIP',
            price=Decimal('200.00'),
            capacity=16,
            color_code='#8B5CF6'
        )
        self.layout = generate_default_seat_layout(self.approved_event, total_rows=4, seats_per_row=8)

    # =========================================================================
    # EVENT APPROVAL WORKFLOW TESTS (Tests 1 - 4 & 16)
    # =========================================================================

    def test_1_user_creates_event_becomes_pending(self):
        """Test 1: Normal user creates an event -> status becomes PENDING."""
        self.client.force_login(self.organizer_user)
        create_url = reverse('organizers:create_event')
        post_data = {
            'title': 'Neon Genesis Fest 2026',
            'category': self.category.id,
            'venue': self.venue.id,
            'short_description': 'Electronic music fest',
            'description': 'Full 2-day music festival',
            'start_date': (timezone.localdate() + timezone.timedelta(days=15)).isoformat(),
            'start_time': '10:00',
            'end_date': (timezone.localdate() + timezone.timedelta(days=15)).isoformat(),
            'end_time': '12:00',
            'total_rows': 6,
            'seats_per_row': 10,
        }
        resp = self.client.post(create_url, post_data)
        self.assertRedirects(resp, reverse('organizers:events'))

        created_event = Event.objects.filter(title='Neon Genesis Fest 2026').first()
        self.assertIsNotNone(created_event)
        self.assertEqual(created_event.status, 'PENDING')
        self.assertTrue(hasattr(created_event, 'seat_layout'))
        self.assertEqual(created_event.seat_layout.seats.count(), 60)

    def test_2_pending_event_hidden_from_public_listings(self):
        """Test 2: Pending event does NOT appear on public home, event list, or detail."""
        pending_event = Event.objects.create(
            title='Secret Underground Show',
            slug='secret-underground-show',
            organizer=self.organizer_user,
            category=self.category,
            venue=self.venue,
            short_description='Pending review',
            description='Not approved yet',
            event_date=timezone.now() + timezone.timedelta(days=5),
            status='PENDING'
        )

        # 1. Home page
        home_resp = self.client.get(reverse('core:home'))
        self.assertNotContains(home_resp, 'Secret Underground Show')

        # 2. Event list page
        list_resp = self.client.get(reverse('events:list'))
        self.assertNotContains(list_resp, 'Secret Underground Show')

        # 3. Public event detail page (anonymous user should get 404)
        detail_resp = self.client.get(reverse('events:detail', kwargs={'slug': pending_event.slug}))
        self.assertEqual(detail_resp.status_code, 404)

        # 4. Seat selection page (anonymous user should get 404)
        seating_resp = self.client.get(reverse('seating:select_seats', kwargs={'slug': pending_event.slug}))
        self.assertEqual(seating_resp.status_code, 404)

    def test_3_admin_approves_event_becomes_live(self):
        """Test 3: Admin approves event -> becomes APPROVED and appears publicly."""
        pending_event = Event.objects.create(
            title='Acoustic Sunset 2026',
            slug='acoustic-sunset-2026',
            organizer=self.organizer_user,
            category=self.category,
            venue=self.venue,
            short_description='Chill sunset vibes',
            description='Live acoustic set',
            event_date=timezone.now() + timezone.timedelta(days=7),
            status='PENDING'
        )
        generate_default_seat_layout(pending_event, total_rows=4, seats_per_row=6)

        # Admin approves
        self.client.force_login(self.admin_user)
        approve_url = reverse('admin_dashboard:event_approve', kwargs={'event_id': pending_event.id})
        approve_resp = self.client.post(approve_url)
        self.assertRedirects(approve_resp, reverse('admin_dashboard:event_approvals'))

        pending_event.refresh_from_db()
        self.assertEqual(pending_event.status, 'APPROVED')
        self.assertEqual(pending_event.admin_reviewed_by, self.admin_user)

        # Verify organizer received in-app notification
        notif = Notification.objects.filter(user=self.organizer_user, title__icontains='Event Approved').first()
        self.assertIsNotNone(notif)

        # Now public user visits
        self.client.logout()
        list_resp = self.client.get(reverse('events:list'))
        self.assertContains(list_resp, 'Acoustic Sunset 2026')

        detail_resp = self.client.get(reverse('events:detail', kwargs={'slug': pending_event.slug}))
        self.assertEqual(detail_resp.status_code, 200)

    def test_4_admin_rejects_event_with_reason(self):
        """Test 4: Admin rejects event -> status becomes REJECTED and reason recorded."""
        pending_event = Event.objects.create(
            title='Questionable Event',
            slug='questionable-event',
            organizer=self.organizer_user,
            category=self.category,
            venue=self.venue,
            short_description='Draft content',
            description='Testing rejection',
            event_date=timezone.now() + timezone.timedelta(days=12),
            status='PENDING'
        )

        self.client.force_login(self.admin_user)
        reject_url = reverse('admin_dashboard:event_reject', kwargs={'event_id': pending_event.id})
        reject_resp = self.client.post(reject_url, {'rejection_reason': 'Missing performer lineup.'})
        self.assertRedirects(reject_resp, reverse('admin_dashboard:event_approvals'))

        pending_event.refresh_from_db()
        self.assertEqual(pending_event.status, 'REJECTED')
        self.assertEqual(pending_event.rejection_reason, 'Missing performer lineup.')

        # Verify public gets 404
        self.client.logout()
        detail_resp = self.client.get(reverse('events:detail', kwargs={'slug': pending_event.slug}))
        self.assertEqual(detail_resp.status_code, 404)

        # Verify organizer sees rejection reason in manage events
        self.client.force_login(self.organizer_user)
        organizer_resp = self.client.get(reverse('organizers:events'))
        self.assertContains(organizer_resp, 'REJECTED')
        self.assertContains(organizer_resp, 'Missing performer lineup.')

    def test_16_unauthorized_user_cannot_access_event_approval(self):
        """Test 16: Regular user cannot access admin approvals."""
        self.client.force_login(self.attendee_user)
        resp = self.client.get(reverse('admin_dashboard:event_approvals'))
        self.assertEqual(resp.status_code, 403)

    # =========================================================================
    # SEAT BOOKING & CONCURRENCY TESTS (Tests 5 - 15)
    # =========================================================================

    def test_5_to_8_seat_map_interaction_and_hold_toggle(self):
        """Tests 5-8: Seat map loads, available seats return green/available, hold toggles."""
        # Test 5: Open approved event seat selection
        resp = self.client.get(reverse('seating:select_seats', kwargs={'slug': self.approved_event.slug}))
        self.assertEqual(resp.status_code, 200)

        # Test 6: Seat API returns AVAILABLE
        api_resp = self.client.get(reverse('seating:seat_map_api', kwargs={'slug': self.approved_event.slug}))
        self.assertEqual(api_resp.status_code, 200)
        data = api_resp.json()
        seat1 = data['seats'][0]
        self.assertEqual(seat1['status'], 'AVAILABLE')

        # Test 7: Hold seat (Green -> Blue)
        hold_url = reverse('seating:hold_seats_api', kwargs={'slug': self.approved_event.slug})
        hold_resp = self.client.post(
            hold_url,
            data={'seat_ids': [seat1['id']]},
            content_type='application/json',
            HTTP_X_REQUESTED_WITH='XMLHttpRequest'
        )
        self.assertEqual(hold_resp.status_code, 200)
        hold_data = hold_resp.json()
        self.assertEqual(hold_data['status'], 'success')
        self.assertEqual(len(hold_data['held_seats']), 1)

        # Test 8: Deselect seat (Blue -> Green)
        release_resp = self.client.post(
            hold_url,
            data={'seat_ids': []},
            content_type='application/json',
            HTTP_X_REQUESTED_WITH='XMLHttpRequest'
        )
        self.assertEqual(release_resp.status_code, 200)
        self.assertEqual(len(release_resp.json()['held_seats']), 0)

    def test_9_to_12_seat_booking_persistence_and_double_booking_rejection(self):
        """Tests 9-12: Booking marks seat BOOKED, stays red on refresh, prevents others from booking."""
        self.client.force_login(self.attendee_user)
        seat = self.layout.seats.first()

        # Hold seat
        hold_url = reverse('seating:hold_seats_api', kwargs={'slug': self.approved_event.slug})
        self.client.post(
            hold_url,
            data={'seat_ids': [seat.id]},
            content_type='application/json',
            HTTP_X_REQUESTED_WITH='XMLHttpRequest'
        )

        # Checkout
        checkout_url = reverse('bookings:checkout', kwargs={'slug': self.approved_event.slug})
        post_data = {
            'billing_name': 'John Doe',
            'contact_email': 'attendee@example.com',
            'contact_phone': '+1234567890',
            f'attendee_name_{seat.id}': 'John Doe Attendee'
        }
        order_resp = self.client.post(checkout_url, post_data)
        self.assertEqual(order_resp.status_code, 302)

        # Test 9: Seat becomes BOOKED in database
        seat.refresh_from_db()
        self.assertEqual(seat.status, 'BOOKED')

        # Test 10: Page refresh -> seat API still returns BOOKED
        map_resp = self.client.get(reverse('seating:seat_map_api', kwargs={'slug': self.approved_event.slug}))
        booked_seat_data = next(s for s in map_resp.json()['seats'] if s['id'] == seat.id)
        self.assertEqual(booked_seat_data['status'], 'BOOKED')

        # Test 11 & 12: Another user tries to book the same seat -> Rejected
        other_user = User.objects.create_user(username='other_user', email='other@test.com', password='Password123!')
        other_client = Client()
        other_client.force_login(other_user)

        other_hold_resp = other_client.post(
            hold_url,
            data={'seat_ids': [seat.id]},
            content_type='application/json',
            HTTP_X_REQUESTED_WITH='XMLHttpRequest'
        )
        self.assertEqual(other_hold_resp.status_code, 409)

    def test_13_simultaneous_double_booking_prevention(self):
        """Test 13: Backend transaction select_for_update prevents simultaneous double booking."""
        seat = self.layout.seats.first()
        
        # User A acquires seat in transaction
        with transaction.atomic():
            s_lock = Seat.objects.select_for_update().get(id=seat.id)
            s_lock.status = 'BOOKED'
            s_lock.save()

        # User B attempts checkout on now-booked seat
        self.client.force_login(self.attendee_user)
        SeatHold.objects.create(
            seat=seat,
            user=self.attendee_user,
            hold_until=timezone.now() + timezone.timedelta(minutes=10)
        )
        checkout_url = reverse('bookings:checkout', kwargs={'slug': self.approved_event.slug})
        post_data = {
            'billing_name': 'Alice User',
            'contact_email': 'alice@test.com',
            'contact_phone': '+1234567890',
        }
        resp = self.client.post(checkout_url, post_data)
        # Verify booking was rejected due to already BOOKED seat
        self.assertFalse(Booking.objects.filter(user=self.attendee_user).exists())

    def test_14_and_15_my_bookings_and_admin_view(self):
        """Tests 14-15: Booking appears in My Bookings and Admin dashboard displays it."""
        seat = self.layout.seats.last()
        seat.status = 'BOOKED'
        seat.save()

        booking = Booking.objects.create(
            user=self.attendee_user,
            event=self.approved_event,
            total_amount=Decimal('202.50'),
            payment_status='PAID',
            billing_name='Jane Attendee',
            contact_email='jane@example.com'
        )
        ticket = Ticket.objects.create(
            booking=booking,
            seat=seat,
            tier=self.tier,
            price_paid=Decimal('200.00'),
            attendee_name='Jane Attendee'
        )

        # Test 14: Attendee opens My Bookings
        self.client.force_login(self.attendee_user)
        my_passes_resp = self.client.get(reverse('bookings:my_tickets'))
        self.assertEqual(my_passes_resp.status_code, 200)
        self.assertContains(my_passes_resp, booking.booking_reference)

        # Test 15: Admin views booking and seat matrix
        self.client.force_login(self.admin_user)
        admin_booking_resp = self.client.get(reverse('admin_dashboard:booking_detail', kwargs={'booking_id': booking.id}))
        self.assertEqual(admin_booking_resp.status_code, 200)
        self.assertContains(admin_booking_resp, booking.booking_reference)

        admin_seats_resp = self.client.get(reverse('admin_dashboard:seats_list') + f'?event={self.approved_event.id}&status=BOOKED')
        self.assertEqual(admin_seats_resp.status_code, 200)
        self.assertContains(admin_seats_resp, seat.seat_code)
