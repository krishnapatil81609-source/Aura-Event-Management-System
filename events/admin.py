from django.contrib import admin
from .models import Category, Venue, Event, TicketTier, EventBookmark, EventReview

class TicketTierInline(admin.TabularInline):
    model = TicketTier
    extra = 1
    fields = ('name', 'tier_type', 'price', 'capacity', 'color_code', 'is_active')

@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ('name', 'slug', 'icon', 'color', 'order')
    prepopulated_fields = {'slug': ('name',)}

@admin.register(Venue)
class VenueAdmin(admin.ModelAdmin):
    list_display = ('name', 'venue_type', 'city', 'state', 'country', 'total_capacity', 'has_seat_map')
    list_filter = ('venue_type', 'has_seat_map', 'city')
    search_fields = ('name', 'city', 'address')
    prepopulated_fields = {'slug': ('name',)}

@admin.register(Event)
class EventAdmin(admin.ModelAdmin):
    list_display = ('title', 'organizer', 'category', 'venue', 'event_date', 'status', 'is_featured', 'is_trending')
    list_filter = ('status', 'category', 'is_featured', 'is_trending', 'event_date')
    search_fields = ('title', 'organizer__username', 'venue__name', 'short_description')
    prepopulated_fields = {'slug': ('title',)}
    inlines = [TicketTierInline]
    actions = ['approve_events', 'reject_events']

    @admin.action(description='Approve selected events and publish')
    def approve_events(self, request, queryset):
        from seating.utils import generate_default_seat_layout
        from seating.models import SeatHold
        for event in queryset:
            event.status = 'PUBLISHED'
            event.save(update_fields=['status'])
            if not hasattr(event, 'seat_layout') or event.seats.count() == 0:
                generate_default_seat_layout(event)
            event.seats.all().update(status='AVAILABLE')
            SeatHold.objects.filter(seat__event=event).delete()

    @admin.action(description='Set selected events to draft/cancelled')
    def reject_events(self, request, queryset):
        queryset.update(status='CANCELLED')

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        from seating.utils import generate_default_seat_layout
        from seating.models import SeatHold
        if not hasattr(form.instance, 'seat_layout') or form.instance.seats.count() == 0:
            generate_default_seat_layout(form.instance)
        if form.instance.status in ['APPROVED', 'PUBLISHED']:
            form.instance.seats.all().update(status='AVAILABLE')
            SeatHold.objects.filter(seat__event=form.instance).delete()

@admin.register(TicketTier)
class TicketTierAdmin(admin.ModelAdmin):
    list_display = ('name', 'event', 'tier_type', 'price', 'capacity', 'is_active')
    list_filter = ('tier_type', 'is_active')
    search_fields = ('name', 'event__title')

@admin.register(EventBookmark)
class EventBookmarkAdmin(admin.ModelAdmin):
    list_display = ('user', 'event', 'created_at')

@admin.register(EventReview)
class EventReviewAdmin(admin.ModelAdmin):
    list_display = ('user', 'event', 'rating', 'created_at')
    list_filter = ('rating', 'created_at')
