from decimal import Decimal
from django.test import TestCase, Client
from django.urls import reverse
from django.utils import timezone
from users.models import User
from events.models import Event, Category, Venue, TicketTier
from seating.models import SeatLayout, Seat, SeatHold
from seating.utils import generate_default_seat_layout
from bookings.models import Booking, Ticket

class BookingAndSeatTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.user1 = User.objects.create_user(
            username='buyer1',
            email='buyer1@auraevents.io',
            password='Password123!',
            first_name='Buyer',
            last_name='One',
            is_verified=True
        )
        self.user2 = User.objects.create_user(
            username='buyer2',
            email='buyer2@auraevents.io',
            password='Password123!',
            first_name='Buyer',
            last_name='Two',
            is_verified=True
        )
        self.organizer = User.objects.create_user(
            username='organizer1',
            email='org@auraevents.io',
            password='Password123!',
            is_organizer=True,
            is_verified=True
        )

        self.category = Category.objects.create(name='Music', slug='music')
        self.venue = Venue.objects.create(name='AURA Arena', city='San Francisco', address='100 Tech Blvd')
        self.event = Event.objects.create(
            title='Electronic Mirage 2026',
            slug='electronic-mirage-2026',
            organizer=self.organizer,
            category=self.category,
            venue=self.venue,
            short_description='Live performance',
            description='Full concert description',
            event_date=timezone.now() + timezone.timedelta(days=10),
            status='PUBLISHED'
        )
        self.vip_tier = TicketTier.objects.create(
            event=self.event,
            name='VIP Diamond',
            tier_type='VIP',
            price=Decimal('150.00'),
            capacity=16,
            color_code='#8B5CF6'
        )
        self.std_tier = TicketTier.objects.create(
            event=self.event,
            name='Standard',
            tier_type='STANDARD',
            price=Decimal('50.00'),
            capacity=32,
            color_code='#10B981'
        )
        self.layout = generate_default_seat_layout(self.event, total_rows=4, seats_per_row=8)

    def test_seat_map_api_returns_seats_and_availability(self):
        url = reverse('seating:api_seat_map', kwargs={'slug': self.event.slug})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data['status'], 'success')
        self.assertTrue(len(data['seats']) > 0)
        self.assertEqual(data['seats'][0]['status'], 'AVAILABLE')

    def test_hold_seats_api_and_checkout_flow(self):
        self.client.force_login(self.user1)
        seat1 = self.layout.seats.first()
        seat2 = self.layout.seats.all()[1]

        # 1. Hold seats
        hold_url = reverse('seating:api_hold_seats', kwargs={'slug': self.event.slug})
        resp1 = self.client.post(
            hold_url,
            data={'seat_ids': [seat1.id, seat2.id]},
            content_type='application/json',
            HTTP_X_REQUESTED_WITH='XMLHttpRequest'
        )
        self.assertEqual(resp1.status_code, 200)
        self.assertEqual(len(resp1.json()['held_seats']), 2)

        # 2. Checkout
        checkout_url = reverse('bookings:checkout', kwargs={'slug': self.event.slug})
        checkout_data = {
            'billing_name': 'Buyer One',
            'contact_email': 'buyer1@auraevents.io',
            'contact_phone': '+15550001111',
        }
        resp2 = self.client.post(checkout_url, checkout_data)
        self.assertEqual(resp2.status_code, 302)

        # 3. Verify Booking & Tickets created in SQLite DB
        booking = Booking.objects.filter(user=self.user1, event=self.event).first()
        self.assertIsNotNone(booking)
        self.assertEqual(booking.payment_status, 'PAID')
        self.assertEqual(booking.tickets.count(), 2)

        # Verify Seats are now BOOKED in DB
        seat1.refresh_from_db()
        seat2.refresh_from_db()
        self.assertEqual(seat1.status, 'BOOKED')
        self.assertEqual(seat2.status, 'BOOKED')

        # Verify QR Code generated on ticket
        ticket = booking.tickets.first()
        self.assertTrue(bool(ticket.qr_code_image))
        self.assertTrue(len(ticket.security_hash) > 0)

    def test_prevent_double_booking_rejects_already_booked_seat(self):
        seat = self.layout.seats.first()
        seat.status = 'BOOKED'
        seat.save()

        # User 2 tries to hold already booked seat
        self.client.force_login(self.user2)
        hold_url = reverse('seating:api_hold_seats', kwargs={'slug': self.event.slug})
        response = self.client.post(
            hold_url,
            data={'seat_ids': [seat.id]},
            content_type='application/json',
            HTTP_X_REQUESTED_WITH='XMLHttpRequest'
        )
        self.assertEqual(response.status_code, 409)
        self.assertIn('is no longer available', response.json()['message'])

    def test_user_cannot_access_another_users_booking(self):
        # Create booking for user1
        booking = Booking.objects.create(
            user=self.user1,
            event=self.event,
            total_amount=Decimal('100.00'),
            payment_status='PAID',
            contact_email=self.user1.email,
            billing_name='User One'
        )

        # User 2 tries to view User 1's confirmation
        self.client.force_login(self.user2)
        url = reverse('bookings:confirmation', kwargs={'reference': booking.booking_reference})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 404)
