from django.contrib import admin
from .models import Booking, Ticket

class TicketInline(admin.TabularInline):
    model = Ticket
    extra = 0
    fields = ('ticket_id', 'seat', 'tier', 'attendee_name', 'price_paid', 'is_used', 'check_in_time')
    readonly_fields = ('ticket_id',)

@admin.register(Booking)
class BookingAdmin(admin.ModelAdmin):
    list_display = ('booking_reference', 'user', 'event', 'total_amount', 'payment_status', 'payment_method', 'created_at')
    list_filter = ('payment_status', 'payment_method', 'created_at')
    search_fields = ('booking_reference', 'user__username', 'user__email', 'billing_name', 'event__title')
    inlines = [TicketInline]

@admin.register(Ticket)
class TicketAdmin(admin.ModelAdmin):
    list_display = ('ticket_id', 'booking', 'seat', 'tier', 'attendee_name', 'is_used', 'check_in_time')
    list_filter = ('is_used', 'tier__tier_type', 'created_at')
    search_fields = ('ticket_id', 'booking__booking_reference', 'attendee_name', 'seat__row_label')
