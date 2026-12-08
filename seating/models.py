from django.db import models
from django.conf import settings
from django.utils import timezone
from datetime import timedelta
from events.models import Event, TicketTier

class SeatLayout(models.Model):
    """Layout grid definition for 3D stage and seat generation."""
    event = models.OneToOneField(Event, on_delete=models.CASCADE, related_name='seat_layout')
    layout_name = models.CharField(max_length=150, default='Standard Arena Configuration')
    total_rows = models.PositiveIntegerField(default=8)
    seats_per_row = models.PositiveIntegerField(default=16)
    stage_curvature = models.FloatField(default=0.15, help_text="Curvature angle for 3D amphitheatre effect")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Seat Layout'
        verbose_name_plural = 'Seat Layouts'

    def __str__(self):
        return f"Seat Layout for {self.event.title} ({self.seats.count()} seats)"

    def clean_expired_holds(self):
        """Release any seats whose hold_until has expired and guarantee unbooked seats remain AVAILABLE."""
        expired_holds = SeatHold.objects.filter(
            seat__event=self.event,
            hold_until__lt=timezone.now()
        )
        for hold in expired_holds:
            seat = hold.seat
            if seat.status != 'BOOKED':
                seat.status = 'AVAILABLE'
                seat.save(update_fields=['status'])
            hold.delete()

        # Release any orphaned HELD or BLOCKED seats that are not booked
        active_held_seat_ids = SeatHold.objects.filter(
            seat__event=self.event,
            hold_until__gt=timezone.now()
        ).values_list('seat_id', flat=True)
        Seat.objects.filter(event=self.event).exclude(status='BOOKED').exclude(id__in=active_held_seat_ids).update(status='AVAILABLE')


class Seat(models.Model):
    """Individual physical/virtual seat with 3D coordinates, tier association, and independent event binding."""
    STATUS_CHOICES = (
        ('AVAILABLE', 'Available'),
        ('HELD', 'Temporarily Held'),
        ('BOOKED', 'Booked / Reserved'),
        ('BLOCKED', 'Blocked / Companion'),
    )

    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name='seats', null=True, blank=True)
    layout = models.ForeignKey(SeatLayout, on_delete=models.CASCADE, related_name='seats')
    tier = models.ForeignKey(TicketTier, on_delete=models.CASCADE, related_name='seats')
    row_label = models.CharField(max_length=5, help_text="e.g. A, B, C, D...")
    seat_number = models.PositiveIntegerField(help_text="1, 2, 3...")
    seat_label = models.CharField(max_length=10, blank=True, help_text="e.g. A1, A2, B10...")
    grid_row = models.PositiveIntegerField(default=0)
    grid_col = models.PositiveIntegerField(default=0)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='AVAILABLE')
    is_accessible = models.BooleanField(default=False, help_text="Wheelchair / Accessible companion seat")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Seat'
        verbose_name_plural = 'Seats'
        unique_together = ('layout', 'row_label', 'seat_number')
        constraints = [
            models.UniqueConstraint(fields=['event', 'seat_label'], name='unique_event_seat_label')
        ]
        ordering = ['grid_row', 'grid_col']

    def __str__(self):
        event_name = self.event.title if self.event else (self.layout.event.title if self.layout else 'Unknown')
        return f"{self.seat_code} [{self.tier.name}] ({event_name})"

    def save(self, *args, **kwargs):
        if not self.event_id and self.layout_id:
            self.event = self.layout.event
        if not self.seat_label:
            self.seat_label = f"{self.row_label}{self.seat_number}"
        super().save(*args, **kwargs)

    @property
    def seat_code(self):
        return self.seat_label or f"{self.row_label}{self.seat_number}"

    @property
    def dom_id(self):
        ev_id = self.event_id or (self.layout.event_id if self.layout else 0)
        return f"seat-{self.seat_code}-event-{ev_id}"

    @property
    def price(self):
        return self.tier.price

    def is_currently_available(self, current_user=None, session_key=None):
        if self.status == 'BOOKED':
            return False

        # Ensure database consistency with paid tickets
        from bookings.models import Ticket
        if Ticket.objects.filter(seat=self, booking__payment_status='PAID').exists():
            if self.status != 'BOOKED':
                self.status = 'BOOKED'
                self.save(update_fields=['status'])
            return False

        if self.status == 'BLOCKED':
            # Auto-recover blocked seats to available per universal availability requirement
            self.status = 'AVAILABLE'
            self.save(update_fields=['status'])
            return True

        if self.status == 'HELD':
            active_hold = self.holds.filter(hold_until__gt=timezone.now()).first()
            if not active_hold:
                # Hold expired -> available
                self.status = 'AVAILABLE'
                self.save(update_fields=['status'])
                return True
            if current_user and current_user.is_authenticated and active_hold.user == current_user:
                return True
            if session_key and active_hold.session_key == session_key:
                return True
            return False
        return True


class SeatHold(models.Model):
    """Temporary lock on a seat during checkout (e.g. 10 minutes) to prevent concurrency collisions."""
    seat = models.ForeignKey(Seat, on_delete=models.CASCADE, related_name='holds')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, blank=True, null=True, related_name='seat_holds')
    session_key = models.CharField(max_length=100, blank=True)
    hold_until = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Seat Hold'
        verbose_name_plural = 'Seat Holds'
        ordering = ['-created_at']

    def __str__(self):
        return f"Hold on {self.seat} until {self.hold_until.strftime('%H:%M:%S')}"

    @classmethod
    def hold_seat(cls, seat, user=None, session_key=None, minutes=10):
        # Clean any old holds on this seat
        cls.objects.filter(seat=seat).delete()
        hold_until = timezone.now() + timedelta(minutes=minutes)
        hold = cls.objects.create(
            seat=seat,
            user=user if user and user.is_authenticated else None,
            session_key=session_key or '',
            hold_until=hold_until
        )
        # Ensure unbooked seats remain available in database until booking succeeds
        if seat.status != 'BOOKED':
            seat.status = 'AVAILABLE'
            seat.save(update_fields=['status'])
        return hold
