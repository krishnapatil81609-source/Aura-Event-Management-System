import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'aura_events.settings')
import django
django.setup()

from events.models import Event
from seating.models import Seat, SeatLayout, SeatHold
from bookings.models import Booking, Ticket, BookingSeat

print("=== CURRENT DATABASE STATE ===")
for ev in Event.objects.all().order_by('id'):
    layout = getattr(ev, 'seat_layout', None)
    total = layout.seats.count() if layout else 0
    avail = layout.seats.filter(status='AVAILABLE').count() if layout else 0
    booked = layout.seats.filter(status='BOOKED').count() if layout else 0
    held = layout.seats.filter(status='HELD').count() if layout else 0
    other = layout.seats.exclude(status__in=['AVAILABLE', 'BOOKED', 'HELD']).count() if layout else 0
    print(f'Event {ev.id}: "{ev.title}" ({ev.status}) | Total: {total} | Avail: {avail} | Booked: {booked} | Held: {held} | Other: {other}')
