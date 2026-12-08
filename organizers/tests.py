from decimal import Decimal
from django.test import TestCase, Client
from django.urls import reverse
from django.utils import timezone
from users.models import User
from events.models import Event, Category, Venue, TicketTier
from bookings.models import Booking, Ticket
from seating.models import Seat

class OrganizerTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.organizer = User.objects.create_user(
            username='main_organizer',
            email='organizer@auraevents.io',
            password='Password123!',
            is_organizer=True,
            is_verified=True
        )
        self.category = Category.objects.create(name='Tech', slug='tech')
        self.venue = Venue.objects.create(name='Silicon Expo Hall', city='Austin', address='500 Innovation Way')

    def test_create_event_view_persists_event_tiers_and_seat_layout(self):
        self.client.force_login(self.organizer)
        url = reverse('organizers:create_event')
        
        event_data = {
            'title': 'Quantum AI Expo 2026',
            'category': self.category.id,
            'venue': self.venue.id,
            'short_description': 'Futuristic AI event',
            'description': 'Full deep dive into quantum computing and generative agents.',
            'event_date': (timezone.now() + timezone.timedelta(days=30)).strftime('%Y-%m-%dT%H:%M'),
            'status': 'PUBLISHED',
            'tier_name[]': ['VIP Diamond', 'Standard Pass'],
            'tier_type[]': ['VIP', 'STANDARD'],
            'tier_price[]': ['199.00', '49.00'],
            'tier_capacity[]': ['32', '64'],
            'tier_color[]': ['#8B5CF6', '#10B981']
        }
        response = self.client.post(url, event_data)
        self.assertRedirects(response, reverse('organizers:events'))

        # Verify Event exists in SQLite DB with PENDING status for approval
        event = Event.objects.filter(title='Quantum AI Expo 2026').first()
        self.assertIsNotNone(event)
        self.assertEqual(event.organizer, self.organizer)
        self.assertEqual(event.status, 'PENDING')

        # Verify Tiers exist in DB
        self.assertEqual(event.tiers.count(), 2)

        # Verify 3D Seat Layout & Seats auto-generated in DB
        self.assertTrue(hasattr(event, 'seat_layout'))
        self.assertTrue(event.seat_layout.seats.count() > 0)

    def test_gate_check_in_api_validates_and_admits_ticket(self):
        self.client.force_login(self.organizer)
        
        # Setup event, booking, ticket
        event = Event.objects.create(
            title='Gate Test Event',
            slug='gate-test-event',
            organizer=self.organizer,
            category=self.category,
            venue=self.venue,
            short_description='Short',
            description='Desc',
            event_date=timezone.now() + timezone.timedelta(days=1),
            status='PUBLISHED'
        )
        tier = TicketTier.objects.create(event=event, name='VIP', tier_type='VIP', price=Decimal('100.00'))
        booking = Booking.objects.create(
            user=self.organizer,
            event=event,
            total_amount=Decimal('100.00'),
            payment_status='PAID',
            contact_email='attendee@example.com',
            billing_name='VIP Attendee'
        )
        ticket = Ticket.objects.create(
            booking=booking,
            tier=tier,
            price_paid=Decimal('100.00'),
            attendee_name='VIP Attendee'
        )

        api_url = reverse('organizers:api_verify_ticket', kwargs={'event_id': event.id})
        
        # 1. Admit ticket with QR payload
        qr_payload = ticket.generate_qr_payload()
        resp1 = self.client.post(
            api_url,
            data={'qr_code': qr_payload},
            content_type='application/json'
        )
        self.assertEqual(resp1.status_code, 200)
        self.assertEqual(resp1.json()['status'], 'success')

        ticket.refresh_from_db()
        self.assertTrue(ticket.is_used)
        self.assertIsNotNone(ticket.check_in_time)

        # 2. Re-scanning admitted ticket returns already_used warning
        resp2 = self.client.post(
            api_url,
            data={'qr_code': qr_payload},
            content_type='application/json'
        )
        self.assertEqual(resp2.status_code, 200)
        self.assertEqual(resp2.json()['status'], 'already_used')
