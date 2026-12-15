import os
from datetime import datetime
from django.db import models
from django.core.exceptions import ValidationError
from django.utils.text import slugify
from django.utils import timezone
from django.conf import settings
from django.core.validators import MinValueValidator, MaxValueValidator
from django.db.models import Avg, Count

class Category(models.Model):
    """Event taxonomy and classifications."""
    name = models.CharField(max_length=100, unique=True)
    slug = models.SlugField(max_length=120, unique=True, blank=True)
    icon = models.CharField(max_length=50, default='calendar', help_text="Icon identifier (e.g. music, cpu, film, mic, trophy, award)")
    description = models.TextField(blank=True)
    color = models.CharField(max_length=20, default='#6366F1', help_text="Accent color hex code")
    order = models.PositiveIntegerField(default=0)

    class Meta:
        verbose_name = 'Category'
        verbose_name_plural = 'Categories'
        ordering = ['order', 'name']

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)
        super().save(*args, **kwargs)

    def active_events_count(self):
        return self.events.filter(status__in=['APPROVED', 'PUBLISHED'], event_date__gte=timezone.now()).count()


class Venue(models.Model):
    """Physical or Virtual Event Venues."""
    VENUE_TYPE_CHOICES = (
        ('ARENA', 'Arena / Stadium'),
        ('THEATRE', 'Grand Theatre / Auditorium'),
        ('CONVENTION', 'Convention Center / Expo'),
        ('CLUB', 'Acoustic Hall / Club'),
        ('OUTDOOR', 'Amphitheatre / Open Air'),
    )

    name = models.CharField(max_length=200)
    slug = models.SlugField(max_length=220, unique=True, blank=True)
    venue_type = models.CharField(max_length=20, choices=VENUE_TYPE_CHOICES, default='THEATRE')
    address = models.CharField(max_length=255)
    city = models.CharField(max_length=100)
    state = models.CharField(max_length=100, blank=True)
    country = models.CharField(max_length=100, default='United States')
    postal_code = models.CharField(max_length=20, blank=True)
    total_capacity = models.PositiveIntegerField(default=500)
    image = models.ImageField(upload_to='venues/', blank=True, null=True)
    has_seat_map = models.BooleanField(default=True, help_text="Enable interactive 3D reserved seating for this venue.")
    google_maps_url = models.CharField(max_length=500, blank=True, default='', help_text="Google Maps location or directions link")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Venue'
        verbose_name_plural = 'Venues'
        ordering = ['name']

    def __str__(self):
        return f"{self.name} ({self.city})"

    def save(self, *args, **kwargs):
        if not self.slug:
            base_slug = slugify(self.name) or 'venue'
            slug = base_slug
            counter = 1
            while Venue.objects.filter(slug=slug).exclude(id=self.id).exists():
                slug = f"{base_slug}-{counter}"
                counter += 1
            self.slug = slug
        super().save(*args, **kwargs)

    @property
    def map_url(self):
        if self.google_maps_url:
            return self.google_maps_url
        import urllib.parse
        query = f"{self.name}, {self.address}, {self.city}"
        return f"https://www.google.com/maps/search/?api=1&query={urllib.parse.quote(query)}"


class Event(models.Model):
    """Primary Event entity supporting multi-tier ticketing and 3D seating."""
    STATUS_CHOICES = (
        ('PENDING', 'Pending Approval'),
        ('APPROVED', 'Approved & Live'),
        ('REJECTED', 'Rejected'),
        ('PUBLISHED', 'Approved & Live (Legacy)'),
        ('DRAFT', 'Draft'),
        ('COMPLETED', 'Completed'),
        ('CANCELLED', 'Cancelled'),
    )

    title = models.CharField(max_length=220)
    slug = models.SlugField(max_length=250, unique=True, blank=True)
    organizer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='organized_events'
    )
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name='events')
    venue = models.ForeignKey(Venue, on_delete=models.PROTECT, related_name='events')
    short_description = models.CharField(max_length=300, help_text="Concise hook displayed on event cards")
    description = models.TextField(help_text="Detailed event itinerary, artists, guidelines")
    banner_image = models.ImageField(upload_to='events/banners/', blank=True, null=True)
    
    event_date = models.DateTimeField(help_text="Start date & time")
    start_date = models.DateField(blank=True, null=True)
    start_time = models.TimeField(blank=True, null=True)
    end_date = models.DateField(blank=True, null=True, help_text="End date")
    end_time = models.TimeField(blank=True, null=True, help_text="End time")
    door_time = models.TimeField(blank=True, null=True, help_text="Doors open time")
    
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='PENDING')
    rejection_reason = models.TextField(blank=True, default='', help_text="Reason provided by admin if event was rejected.")
    admin_reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='reviewed_events'
    )
    admin_reviewed_at = models.DateTimeField(null=True, blank=True)
    
    is_featured = models.BooleanField(default=False, help_text="Highlight on homepage showcase")
    is_trending = models.BooleanField(default=False, help_text="Show in trending radar")
    
    age_restriction = models.CharField(max_length=50, default='All Ages', help_text="e.g. 18+, 21+, All Ages")
    dress_code = models.CharField(max_length=100, blank=True, default='Smart Casual')
    google_maps_url = models.CharField(max_length=500, blank=True, default='', help_text="Google Maps link or location URL")
    
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Event'
        verbose_name_plural = 'Events'
        ordering = ['event_date']

    def __str__(self):
        return f"{self.title} ({self.event_date.strftime('%b %d, %Y')})"

    def clean(self):
        errors = {}
        if self.start_date and self.start_date < timezone.localdate():
            errors['start_date'] = "Start date cannot be in the past."
        if self.start_date and self.end_date:
            if self.end_date < self.start_date:
                errors['end_date'] = "End date cannot be before the start date."
            elif self.end_date == self.start_date and self.start_time and self.end_time and self.end_time <= self.start_time:
                errors['end_time'] = "End time must be after the start time when the event is on the same day."
        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        if self.start_date and self.start_time:
            start_datetime = datetime.combine(self.start_date, self.start_time)
            self.event_date = timezone.make_aware(start_datetime) if settings.USE_TZ else start_datetime
        if not self.slug:
            base_slug = slugify(self.title)
            slug = base_slug
            counter = 1
            while Event.objects.filter(slug=slug).exclude(id=self.id).exists():
                slug = f"{base_slug}-{counter}"
                counter += 1
            self.slug = slug
        super().save(*args, **kwargs)

    @property
    def is_upcoming(self):
        return self.event_date >= timezone.now()

    @property
    def starting_price(self):
        cheapest_tier = self.tiers.filter(is_active=True).order_by('price').first()
        return cheapest_tier.price if cheapest_tier else 0

    @property
    def total_seats_count(self):
        if hasattr(self, 'seat_layout'):
            return self.seat_layout.seats.count()
        return sum(tier.capacity for tier in self.tiers.all())

    @property
    def total_seats(self):
        return self.total_seats_count

    @property
    def available_seats_count(self):
        if hasattr(self, 'seat_layout'):
            return self.seat_layout.seats.filter(status='AVAILABLE').count()
        booked = sum(tier.tickets.filter(booking__payment_status='PAID').count() for tier in self.tiers.all())
        return max(0, self.total_seats_count - booked)

    @property
    def average_rating(self):
        avg = self.reviews.aggregate(Avg('rating'))['rating__avg']
        return round(avg, 1) if avg else 4.9

    @property
    def reviews_count(self):
        return self.reviews.count()

    @property
    def map_url(self):
        if self.google_maps_url:
            url = self.google_maps_url.strip()
            if 'src="' in url:
                import re
                m = re.search(r'src="([^"]+)"', url)
                if m:
                    return m.group(1)
            return url
        if hasattr(self, 'venue') and self.venue:
            return self.venue.map_url
        return "https://www.google.com/maps"

    @property
    def map_embed_url(self):
        import urllib.parse
        if self.google_maps_url and ('output=embed' in self.google_maps_url or 'embed' in self.google_maps_url):
            url = self.google_maps_url.strip()
            if 'src="' in url:
                import re
                m = re.search(r'src="([^"]+)"', url)
                if m:
                    return m.group(1)
            return url
        if hasattr(self, 'venue') and self.venue:
            query = f"{self.venue.name}, {self.venue.address}, {self.venue.city}"
            return f"https://maps.google.com/maps?q={urllib.parse.quote(query)}&t=&z=15&ie=UTF8&iwloc=&output=embed"
        return ""


class TicketTier(models.Model):
    """Pricing Tiers & Perks (VIP, Premium, Standard, Balcony, etc.)"""
    TIER_TYPE_CHOICES = (
        ('VIP', 'VIP Diamond / Front Row'),
        ('PREMIUM', 'Premium Gold / Center'),
        ('STANDARD', 'Standard Silver / Stalls'),
        ('ECONOMY', 'Economy / Balcony'),
    )

    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name='tiers')
    name = models.CharField(max_length=100)
    tier_type = models.CharField(max_length=20, choices=TIER_TYPE_CHOICES, default='STANDARD')
    price = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(0)])
    capacity = models.PositiveIntegerField(default=100)
    description = models.TextField(blank=True, help_text="e.g. Backstage pass, complimentary beverage, premium cushion seating")
    color_code = models.CharField(max_length=20, default='#6366F1', help_text="Hex color for 3D seat rendering")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Ticket Tier'
        verbose_name_plural = 'Ticket Tiers'
        ordering = ['-price']

    def __str__(self):
        return f"{self.name} - ${self.price} ({self.event.title})"

    def available_count(self):
        sold_count = self.tickets.filter(booking__payment_status='PAID').count()
        return max(0, self.capacity - sold_count)


class EventBookmark(models.Model):
    """User Saved / Favorited Events."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='bookmarks')
    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name='bookmarked_by')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Event Bookmark'
        verbose_name_plural = 'Event Bookmarks'
        unique_together = ('user', 'event')
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.user.username} saved {self.event.title}"


class EventReview(models.Model):
    """Attendee reviews and ratings."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='reviews')
    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name='reviews')
    rating = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(5)], default=5)
    review_text = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Event Review'
        verbose_name_plural = 'Event Reviews'
        unique_together = ('user', 'event')
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.rating}★ by {self.user.username} for {self.event.title}"
