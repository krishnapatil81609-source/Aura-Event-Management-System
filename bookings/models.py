import uuid
import hashlib
import random
import string
from django.db import models
from django.conf import settings
from django.utils import timezone
from events.models import Event, TicketTier
from seating.models import Seat

class Booking(models.Model):
    """Transaction and Order entity for event ticket purchases."""
    PAYMENT_STATUS_CHOICES = (
        ('PENDING', 'Pending Payment'),
        ('PAID', 'Payment Confirmed / Active'),
        ('FAILED', 'Payment Failed'),
        ('REFUNDED', 'Refunded'),
        ('CANCELLED', 'Cancelled'),
    )

    PAYMENT_METHOD_CHOICES = (
        ('CREDIT_CARD', 'Credit / Debit Card'),
        ('APPLE_PAY', 'Apple Pay'),
        ('GOOGLE_PAY', 'Google Pay'),
        ('PAYPAL', 'PayPal Express'),
        ('CRYPTO', 'Web3 / Crypto'),
    )

    booking_reference = models.CharField(max_length=20, unique=True, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='bookings')
    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name='bookings')
    
    total_amount = models.DecimalField(max_digits=10, decimal_places=2)
    service_fee = models.DecimalField(max_digits=10, decimal_places=2, default=0.00)
    discount_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0.00)
    
    payment_status = models.CharField(max_length=20, choices=PAYMENT_STATUS_CHOICES, default='PENDING')
    payment_method = models.CharField(max_length=30, choices=PAYMENT_METHOD_CHOICES, default='CREDIT_CARD')
    payment_transaction_id = models.CharField(max_length=100, blank=True)
    
    contact_email = models.EmailField()
    contact_phone = models.CharField(max_length=30, blank=True)
    billing_name = models.CharField(max_length=150)
    
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Booking'
        verbose_name_plural = 'Bookings'
        ordering = ['-created_at']

    def __str__(self):
        return f"Order #{self.booking_reference} - {self.event.title} (${self.total_amount})"

    def save(self, *args, **kwargs):
        if not self.booking_reference:
            # Generate clean alphanumeric reference (e.g. AUR-782910)
            rand_code = ''.join(random.choices(string.digits, k=6))
            self.booking_reference = f"AUR-{rand_code}"
            while Booking.objects.filter(booking_reference=self.booking_reference).exists():
                rand_code = ''.join(random.choices(string.digits, k=6))
                self.booking_reference = f"AUR-{rand_code}"
        super().save(*args, **kwargs)

    @property
    def ticket_count(self):
        return self.tickets.count()


class Ticket(models.Model):
    """Verifiable Digital Ticket with cryptographic token and QR Code."""
    ticket_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    booking = models.ForeignKey(Booking, on_delete=models.CASCADE, related_name='tickets')
    seat = models.ForeignKey(Seat, on_delete=models.SET_NULL, null=True, blank=True, related_name='tickets')
    tier = models.ForeignKey(TicketTier, on_delete=models.CASCADE, related_name='tickets')
    
    attendee_name = models.CharField(max_length=150, blank=True)
    price_paid = models.DecimalField(max_digits=10, decimal_places=2)
    qr_code_image = models.ImageField(upload_to='tickets/qr_codes/', blank=True, null=True)
    security_hash = models.CharField(max_length=64, blank=True, editable=False)
    
    is_used = models.BooleanField(default=False, help_text="Ticket has been scanned and admitted at gate.")
    check_in_time = models.DateTimeField(null=True, blank=True)
    checked_in_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='scanned_tickets'
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Ticket'
        verbose_name_plural = 'Tickets'
        ordering = ['-created_at']

    def __str__(self):
        seat_desc = self.seat.seat_code if self.seat else 'GA'
        return f"Ticket {self.ticket_id.hex[:8].upper()} ({self.tier.name} - Seat {seat_desc})"

    def save(self, *args, **kwargs):
        if not self.security_hash:
            # Generate cryptographic verification hash
            raw_signature = f"{self.ticket_id}:{self.booking.event_id}:{self.booking.user_id}:{settings.SECRET_KEY}"
            self.security_hash = hashlib.sha256(raw_signature.encode('utf-8')).hexdigest()
        super().save(*args, **kwargs)

    @property
    def event(self):
        return self.booking.event

    @property
    def short_id(self):
        return str(self.ticket_id)[:8].upper()

    def generate_qr_payload(self):
        """Standardized JSON/URL verification payload."""
        return f"AURA_VERIFY:{self.ticket_id}:{self.security_hash[:16]}"


class BookingSeat(models.Model):
    """Direct mapping between an event booking and its reserved physical seat."""
    booking = models.ForeignKey(Booking, on_delete=models.CASCADE, related_name='booking_seats')
    seat = models.ForeignKey(Seat, on_delete=models.CASCADE, related_name='booking_seats')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Booking Seat'
        verbose_name_plural = 'Booking Seats'
        constraints = [
            models.UniqueConstraint(
                fields=['booking', 'seat'],
                name='unique_booking_seat'
            )
        ]

    def __str__(self):
        return f"Seat {self.seat.seat_code} in Booking #{self.booking.booking_reference}"
