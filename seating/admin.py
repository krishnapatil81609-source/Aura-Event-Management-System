from django.contrib import admin
from .models import SeatLayout, Seat, SeatHold

class SeatInline(admin.TabularInline):
    model = Seat
    extra = 0
    fields = ('row_label', 'seat_number', 'tier', 'status', 'is_accessible')
    readonly_fields = ('grid_row', 'grid_col')

@admin.register(SeatLayout)
class SeatLayoutAdmin(admin.ModelAdmin):
    list_display = ('event', 'layout_name', 'total_rows', 'seats_per_row', 'created_at')
    inlines = [SeatInline]

@admin.register(Seat)
class SeatAdmin(admin.ModelAdmin):
    list_display = ('seat_code', 'layout', 'tier', 'status', 'is_accessible')
    list_filter = ('status', 'tier__tier_type', 'is_accessible')
    search_fields = ('row_label', 'seat_number', 'layout__event__title')

@admin.register(SeatHold)
class SeatHoldAdmin(admin.ModelAdmin):
    list_display = ('seat', 'user', 'session_key', 'hold_until', 'created_at')
    list_filter = ('hold_until', 'created_at')
