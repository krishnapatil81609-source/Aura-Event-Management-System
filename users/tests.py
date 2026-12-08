from django.test import TestCase, Client
from django.urls import reverse
from django.utils import timezone
from datetime import timedelta
from users.models import User, OTPVerification

class UserAuthenticationTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.verified_user = User.objects.create_user(
            username='verified_user',
            email='verified@auraevents.io',
            password='ComplexPassword123!',
            first_name='Verified',
            last_name='User',
            is_verified=True
        )
        self.unverified_user = User.objects.create_user(
            username='unverified_user',
            email='unverified@auraevents.io',
            password='ComplexPassword123!',
            first_name='Unverified',
            last_name='User',
            is_verified=False
        )

    def test_registration_flow_creates_unverified_user_and_otp(self):
        url = reverse('users:register')
        data = {
            'username': 'new_attendee',
            'email': 'attendee@auraevents.io',
            'first_name': 'New',
            'last_name': 'Attendee',
            'phone': '+15551234567',
            'password': 'StrongPassword2026!',
            'confirm_password': 'StrongPassword2026!',
        }
        response = self.client.post(url, data)
        self.assertRedirects(response, reverse('users:verify_otp'))
        
        # User created in DB
        user = User.objects.get(username='new_attendee')
        self.assertFalse(user.is_verified)
        
        # OTP generated in DB
        otp = OTPVerification.objects.filter(user=user, otp_type='EMAIL_VERIFY', is_used=False).first()
        self.assertIsNotNone(otp)
        self.assertEqual(len(otp.code), 6)
        self.assertTrue(otp.is_valid())

    def test_registration_rejects_duplicate_email(self):
        url = reverse('users:register')
        data = {
            'username': 'unique_user',
            'email': 'verified@auraevents.io', # Duplicate email
            'password': 'StrongPassword2026!',
            'confirm_password': 'StrongPassword2026!',
        }
        response = self.client.post(url, data)
        self.assertEqual(response.status_code, 200)
        self.assertFormError(response, 'form', 'email', 'An account with this email address already exists. Please log in or use a different email.')

    def test_registration_rejects_weak_password(self):
        url = reverse('users:register')
        data = {
            'username': 'weak_user',
            'email': 'weak@auraevents.io',
            'password': '123',
            'confirm_password': '123',
        }
        response = self.client.post(url, data)
        self.assertEqual(response.status_code, 200)
        self.assertIn('password', response.context['form'].errors)

    def test_verify_otp_success_activates_user_and_logs_in(self):
        otp = OTPVerification.generate_otp(self.unverified_user, otp_type='EMAIL_VERIFY', valid_minutes=5)
        
        # Set pending user in session
        session = self.client.session
        session['pending_verification_user_id'] = self.unverified_user.id
        session.save()

        url = reverse('users:verify_otp')
        response = self.client.post(url, {'code': otp.code})
        self.assertRedirects(response, reverse('core:home'))

        # Verify DB status updated
        self.unverified_user.refresh_from_db()
        self.assertTrue(self.unverified_user.is_verified)
        
        otp.refresh_from_db()
        self.assertTrue(otp.is_used)

    def test_verify_otp_invalid_code_increments_attempts(self):
        otp = OTPVerification.generate_otp(self.unverified_user, otp_type='EMAIL_VERIFY', valid_minutes=5)
        
        session = self.client.session
        session['pending_verification_user_id'] = self.unverified_user.id
        session.save()

        url = reverse('users:verify_otp')
        response = self.client.post(url, {'code': '000000'}) # wrong code
        self.assertEqual(response.status_code, 200)

        otp.refresh_from_db()
        self.assertEqual(otp.attempts, 1)
        self.assertFalse(otp.is_used)

        self.unverified_user.refresh_from_db()
        self.assertFalse(self.unverified_user.is_verified)

    def test_verify_otp_expired_code_fails(self):
        otp = OTPVerification.objects.create(
            user=self.unverified_user,
            code='123456',
            otp_type='EMAIL_VERIFY',
            expires_at=timezone.now() - timedelta(minutes=1),
            is_used=False
        )
        session = self.client.session
        session['pending_verification_user_id'] = self.unverified_user.id
        session.save()

        url = reverse('users:verify_otp')
        response = self.client.post(url, {'code': '123456'})
        self.assertEqual(response.status_code, 200)
        self.unverified_user.refresh_from_db()
        self.assertFalse(self.unverified_user.is_verified)

    def test_login_with_username_and_with_email(self):
        url = reverse('users:login')
        
        # 1. Login with username
        resp1 = self.client.post(url, {'username': 'verified_user', 'password': 'ComplexPassword123!'})
        self.assertRedirects(resp1, reverse('core:home'))
        self.client.logout()

        # 2. Login with email
        resp2 = self.client.post(url, {'username': 'verified@auraevents.io', 'password': 'ComplexPassword123!'})
        self.assertRedirects(resp2, reverse('core:home'))
        self.client.logout()

    def test_unverified_user_login_is_gated_and_redirects_to_otp(self):
        url = reverse('users:login')
        response = self.client.post(url, {'username': 'unverified_user', 'password': 'ComplexPassword123!'})
        self.assertRedirects(response, reverse('users:verify_otp'))
        self.assertEqual(self.client.session.get('pending_verification_user_id'), self.unverified_user.id)

    def test_forgot_and_reset_password_flow(self):
        # 1. Forgot password request
        forgot_url = reverse('users:forgot_password')
        resp1 = self.client.post(forgot_url, {'email': 'verified@auraevents.io'})
        self.assertRedirects(resp1, reverse('users:reset_password'))

        # Get generated OTP
        otp = OTPVerification.objects.filter(user=self.verified_user, otp_type='PASSWORD_RESET', is_used=False).first()
        self.assertIsNotNone(otp)

        # 2. Reset password with OTP
        reset_url = reverse('users:reset_password')
        resp2 = self.client.post(reset_url, {
            'code': otp.code,
            'password': 'BrandNewPassword2026!',
            'confirm_password': 'BrandNewPassword2026!'
        })
        self.assertRedirects(resp2, reverse('users:login'))

        # Check new password works
        self.verified_user.refresh_from_db()
        self.assertTrue(self.verified_user.check_password('BrandNewPassword2026!'))
