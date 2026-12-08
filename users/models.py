import secrets
from django.db import models
from django.contrib.auth.models import AbstractUser
from django.utils import timezone
from datetime import timedelta

class User(AbstractUser):
    """Custom User Model supporting Attendees, Organizers, and Admins."""
    email = models.EmailField(unique=True)
    phone = models.CharField(max_length=20, blank=True)
    is_organizer = models.BooleanField(default=False, help_text="Designates whether the user can create and manage events.")
    is_attendee = models.BooleanField(default=True, help_text="Designates whether the user can book tickets.")
    is_verified = models.BooleanField(default=False, help_text="Email or Phone OTP verified status.")
    avatar = models.ImageField(upload_to='avatars/', blank=True, null=True)
    bio = models.TextField(blank=True)
    company_name = models.CharField(max_length=150, blank=True, help_text="Organization / Host Entity Name")
    website = models.URLField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    USERNAME_FIELD = 'username'
    REQUIRED_FIELDS = ['email']

    class Meta:
        verbose_name = 'User'
        verbose_name_plural = 'Users'
        ordering = ['-date_joined']

    def __str__(self):
        return f"{self.get_full_name() or self.username} ({'Organizer' if self.is_organizer else 'Attendee'})"

    def get_display_name(self):
        if self.first_name or self.last_name:
            return f"{self.first_name} {self.last_name}".strip()
        return self.username

    def unread_notifications_count(self):
        return self.notifications.filter(is_read=False).count()


class OTPVerification(models.Model):
    """Secure OTP tokens for Account Verification, Login, and Password Resets."""
    OTP_TYPE_CHOICES = (
        ('EMAIL_VERIFY', 'Email Verification'),
        ('PASSWORD_RESET', 'Password Reset'),
        ('LOGIN_2FA', 'Two-Factor Authentication'),
    )

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='otps')
    code = models.CharField(max_length=6)
    otp_type = models.CharField(max_length=20, choices=OTP_TYPE_CHOICES, default='EMAIL_VERIFY')
    attempts = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    is_used = models.BooleanField(default=False)

    class Meta:
        verbose_name = 'OTP Verification'
        verbose_name_plural = 'OTP Verifications'
        ordering = ['-created_at']

    def __str__(self):
        return f"OTP for {self.user.username} [{self.otp_type}] - {'Used' if self.is_used else 'Active'}"

    @classmethod
    def generate_otp(cls, user, otp_type='EMAIL_VERIFY', valid_minutes=5):
        """Generates a cryptographically secure 6-digit OTP."""
        # Invalidate old unused OTPs of the same type
        cls.objects.filter(user=user, otp_type=otp_type, is_used=False).update(is_used=True)
        
        # 6-digit cryptographically random numeric code
        code = f"{secrets.randbelow(1000000):06d}"
        expires_at = timezone.now() + timedelta(minutes=valid_minutes)
        return cls.objects.create(
            user=user,
            code=code,
            otp_type=otp_type,
            expires_at=expires_at,
            attempts=0
        )

    def is_valid(self):
        """Checks whether OTP is active, not expired, and below maximum attempts."""
        return not self.is_used and timezone.now() <= self.expires_at and self.attempts < 5


class Notification(models.Model):
    """In-app notifications for attendees, organizers, and staff."""
    NOTIFICATION_TYPES = (
        ('BOOKING', 'Booking Confirmed'),
        ('PAYMENT', 'Payment Status'),
        ('EVENT_UPDATE', 'Event Update'),
        ('APPROVAL', 'Organizer Approval'),
        ('CHECKIN', 'Ticket Check-in'),
        ('SYSTEM', 'System Alert'),
        ('SECURITY', 'Security Alert'),
    )

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='notifications')
    title = models.CharField(max_length=200)
    message = models.TextField()
    notification_type = models.CharField(max_length=20, choices=NOTIFICATION_TYPES, default='SYSTEM')
    link = models.CharField(max_length=255, blank=True)
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Notification'
        verbose_name_plural = 'Notifications'
        ordering = ['-created_at']

    def __str__(self):
        return f"Notification for {self.user.username}: {self.title}"
