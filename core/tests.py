from decimal import Decimal
from django.test import TestCase, Client
from django.urls import reverse
from django.utils import timezone
from users.models import User, OTPVerification
from events.models import Event, Category, Venue, TicketTier
from seating.models import Seat, SeatLayout
from seating.utils import generate_default_seat_layout
from bookings.models import Booking, Ticket

class EndToEndJourneyTest(TestCase):
    """
    Simulates the complete user journey:
    Register → Real Email OTP in DB → Verify Email → Login (with email/username) →
    Browse Events → Open Event Details → Select 3D Seats → Confirm Checkout →
    Save Booking & Tickets in SQLite → Generate Unique Booking Ref & QR →
    Access My Bookings Vault → Logout → Login Again → Verify All Bookings Persist.
    """
    def setUp(self):
        self.client = Client()
        self.organizer = User.objects.create_user(
            username='host_agency',
            email='host@auraevents.io',
            password='HostPassword123!',
            is_organizer=True,
            is_verified=True
        )
        self.cat = Category.objects.create(name='Electronic Odyssey', slug='electronic')
        self.venue = Venue.objects.create(name='Horizon Arena', city='Seattle', address='100 Aurora Ave')
        self.event = Event.objects.create(
            title='Aurora Lights Festival 2026',
            slug='aurora-lights-2026',
            organizer=self.organizer,
            category=self.cat,
            venue=self.venue,
            short_description='An immersive visual and sonic spectacle',
            description='Full event information and artist line-up',
            event_date=timezone.now() + timezone.timedelta(days=14),
            status='PUBLISHED'
        )
        self.vip_tier = TicketTier.objects.create(
            event=self.event,
            name='VIP Lounge',
            tier_type='VIP',
            price=Decimal('180.00'),
            capacity=16,
            color_code='#8B5CF6'
        )
        self.std_tier = TicketTier.objects.create(
            event=self.event,
            name='Standard Seat',
            tier_type='STANDARD',
            price=Decimal('60.00'),
            capacity=48,
            color_code='#10B981'
        )
        self.layout = generate_default_seat_layout(self.event, total_rows=4, seats_per_row=8)

    def test_complete_e2e_user_lifecycle_and_booking_persistence(self):
        # 1. Registration
        reg_url = reverse('users:register')
        reg_data = {
            'username': 'jordan_flux',
            'email': 'jordan@fluxaudio.io',
            'first_name': 'Jordan',
            'last_name': 'Flux',
            'phone': '+15559876543',
            'password': 'SecurePassword2026!',
            'confirm_password': 'SecurePassword2026!',
        }
        reg_resp = self.client.post(reg_url, reg_data)
        self.assertRedirects(reg_resp, reverse('users:verify_otp'))

        user = User.objects.get(username='jordan_flux')
        self.assertFalse(user.is_verified)

        # 2. Email OTP Generated in SQLite
        otp = OTPVerification.objects.filter(user=user, otp_type='EMAIL_VERIFY', is_used=False).first()
        self.assertIsNotNone(otp)
        self.assertEqual(len(otp.code), 6)
        self.assertTrue(otp.is_valid())

        # 3. Verify Email with OTP
        verify_url = reverse('users:verify_otp')
        verify_resp = self.client.post(verify_url, {'code': otp.code})
        self.assertRedirects(verify_resp, reverse('core:home'))

        user.refresh_from_db()
        self.assertTrue(user.is_verified)

        # 4. Browse Events
        events_resp = self.client.get(reverse('events:list'))
        self.assertEqual(events_resp.status_code, 200)

        # 5. Open Event Details
        detail_resp = self.client.get(reverse('events:detail', kwargs={'slug': self.event.slug}))
        self.assertEqual(detail_resp.status_code, 200)

        # 6. Select Available Seats via 3D API
        seat1 = self.layout.seats.first()
        seat2 = self.layout.seats.all()[1]
        
        hold_url = reverse('seating:api_hold_seats', kwargs={'slug': self.event.slug})
        hold_resp = self.client.post(
            hold_url,
            data={'seat_ids': [seat1.id, seat2.id]},
            content_type='application/json',
            HTTP_X_REQUESTED_WITH='XMLHttpRequest'
        )
        self.assertEqual(hold_resp.status_code, 200)
        self.assertEqual(len(hold_resp.json()['held_seats']), 2)

        # 7. Confirm Booking & Checkout
        checkout_url = reverse('bookings:checkout', kwargs={'slug': self.event.slug})
        checkout_data = {
            'billing_name': 'Jordan Flux',
            'contact_email': 'jordan@fluxaudio.io',
            'contact_phone': '+15559876543',
        }
        checkout_resp = self.client.post(checkout_url, checkout_data)
        self.assertEqual(checkout_resp.status_code, 302)

        # 8. Verify Booking Saved Permanently to SQLite
        booking = Booking.objects.filter(user=user, event=self.event).first()
        self.assertIsNotNone(booking)
        self.assertEqual(booking.payment_status, 'PAID')
        self.assertTrue(booking.booking_reference.startswith('AUR-'))
        self.assertEqual(booking.tickets.count(), 2)

        # 9. Verify QR Code Generated on each digital ticket
        for t in booking.tickets.all():
            self.assertTrue(bool(t.qr_code_image))
            self.assertTrue(len(t.security_hash) > 0)
            self.assertIn('AURA_VERIFY', t.generate_qr_payload())

        # 10. Access My Bookings Vault
        vault_resp = self.client.get(reverse('bookings:my_tickets'))
        self.assertEqual(vault_resp.status_code, 200)
        self.assertContains(vault_resp, booking.booking_reference)

        # 11. Logout
        logout_resp = self.client.get(reverse('users:logout'))
        self.assertRedirects(logout_resp, reverse('core:home'))

        # 12. Login Again (using Email instead of Username)
        login_url = reverse('users:login')
        login_resp = self.client.post(login_url, {
            'username': 'jordan@fluxaudio.io', # Login with email
            'password': 'SecurePassword2026!'
        })
        self.assertRedirects(login_resp, reverse('core:home'))

        # 13. Verify Booking & Tickets Still Persist in SQLite
        persisted_booking = Booking.objects.filter(user=user, event=self.event).first()
        self.assertIsNotNone(persisted_booking)
        self.assertEqual(persisted_booking.tickets.count(), 2)
        
        # Verify seats remain locked as BOOKED
        seat1.refresh_from_db()
        seat2.refresh_from_db()
        self.assertEqual(seat1.status, 'BOOKED')
        self.assertEqual(seat2.status, 'BOOKED')

    def test_global_statistics_calculated_dynamically(self):
        home_resp = self.client.get(reverse('core:home'))
        self.assertEqual(home_resp.status_code, 200)
        stats = home_resp.context['stats']
        
        self.assertIn('total_users', stats)
        self.assertIn('total_events', stats)
        self.assertIn('total_bookings', stats)
        self.assertIn('rating', stats)
        self.assertEqual(stats['raw_events'], 1)
        self.assertEqual(stats['raw_users'], 1)

    def test_contact_with_me_form_submission_and_persistence(self):
        from django.core import mail
        from django.conf import settings
        from core.models import ContactMessage
        mail.outbox.clear()

        contact_url = reverse('core:contact_submit')
        form_data = {
            'name': 'Devin Supertramp',
            'email': 'devin@cinema.io',
            'subject': 'Arena Booking Inquiry',
            'message': 'We would like to host our 2026 film premiere with 3D seat mapping at Horizon Arena.'
        }
        resp = self.client.post(contact_url, form_data)
        self.assertRedirects(resp, reverse('core:home'))

        # Verify saved in SQLite database
        msg = ContactMessage.objects.filter(email='devin@cinema.io').first()
        self.assertIsNotNone(msg)
        self.assertEqual(msg.name, 'Devin Supertramp')
        self.assertFalse(msg.is_read)

        # Verify email notification sent via EmailMessage
        self.assertEqual(len(mail.outbox), 1)
        sent_mail = mail.outbox[0]
        self.assertIn('Devin Supertramp', sent_mail.body)
        self.assertIn('devin@cinema.io', sent_mail.body)
        self.assertIn('Horizon Arena', sent_mail.body)
        self.assertEqual(sent_mail.to, [settings.EMAIL_HOST_USER])
        self.assertEqual(sent_mail.from_email, settings.DEFAULT_FROM_EMAIL)
        self.assertEqual(sent_mail.reply_to, ['devin@cinema.io'])

    def test_indian_mobile_number_registration(self):
        from users.forms import UserRegistrationForm
        form = UserRegistrationForm(data={
            'username': 'rajesh_kumar',
            'email': 'rajesh@example.in',
            'first_name': 'Rajesh',
            'last_name': 'Kumar',
            'phone': '9876543210',
            'password': 'StrongPassword99!',
            'confirm_password': 'StrongPassword99!',
        })
        self.assertTrue(form.is_valid(), form.errors)
        user = form.save()
        self.assertEqual(user.phone, '+91 98765 43210')

    def test_1_to_5_star_rating_submission_and_event_detail(self):
        from events.models import EventReview
        attendee = User.objects.create_user(
            username='sara_fan',
            email='sara@fan.io',
            password='Password123!',
            is_verified=True
        )
        self.client.force_login(attendee)

        # Submit 5 Star Rating
        review_url = reverse('events:submit_review', kwargs={'slug': self.event.slug})
        resp = self.client.post(review_url, {
            'rating': 5,
            'review_text': 'Exceptional sound stage and pristine 3D seat view!'
        })
        self.assertRedirects(resp, reverse('events:detail', kwargs={'slug': self.event.slug}))

        # Verify DB review persistence
        review = EventReview.objects.filter(user=attendee, event=self.event).first()
        self.assertIsNotNone(review)
        self.assertEqual(review.rating, 5)

        # Verify detail page includes 5-star rating matrix
        detail_resp = self.client.get(reverse('events:detail', kwargs={'slug': self.event.slug}))
        self.assertEqual(detail_resp.status_code, 200)
        self.assertEqual(detail_resp.context['total_reviews'], 1)
        self.assertEqual(detail_resp.context['star_breakdown'][0]['star'], 5)
        self.assertEqual(detail_resp.context['star_breakdown'][0]['count'], 1)

    def test_ajax_contact_submission(self):
        from django.core import mail
        from core.models import ContactMessage
        mail.outbox.clear()

        contact_url = reverse('core:contact_submit')
        form_data = {
            'name': 'Priya Patel',
            'email': 'priya@techfest.in',
            'subject': 'Sponsorship Query',
            'message': 'Looking to partner with AURA for our 2026 tech summit.'
        }
        resp = self.client.post(contact_url, form_data, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data['status'], 'success')

        # Verify saved in DB
        msg = ContactMessage.objects.filter(email='priya@techfest.in').first()
        self.assertIsNotNone(msg)
        self.assertEqual(msg.name, 'Priya Patel')

        # Verify email was dispatched
        self.assertEqual(len(mail.outbox), 1)
        sent_mail = mail.outbox[0]
        self.assertIn('Priya Patel', sent_mail.body)
        self.assertEqual(sent_mail.reply_to, ['priya@techfest.in'])

    def test_contact_form_email_failure_gracefully_handled(self):
        from unittest.mock import patch
        from core.models import ContactMessage

        contact_url = reverse('core:contact_submit')
        form_data = {
            'name': 'Failing Sender',
            'email': 'fail@sender.com',
            'subject': 'Failure Test',
            'message': 'Testing SMTP failure handling.'
        }
        with patch('django.core.mail.EmailMessage.send', side_effect=Exception('SMTP connection timeout')):
            resp = self.client.post(contact_url, form_data, follow=True)
            self.assertRedirects(resp, reverse('core:home'))

            # Message is still saved to DB
            msg = ContactMessage.objects.filter(email='fail@sender.com').first()
            self.assertIsNotNone(msg)

            # Inspect flash error message
            messages_list = list(resp.context['messages'])
            self.assertTrue(any("unable to send the email notification" in m.message for m in messages_list))

