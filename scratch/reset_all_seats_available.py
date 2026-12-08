import os
import sys
import django

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'aura_events.settings')
django.setup()

from events.models import Event
from seating.models import Seat, SeatLayout, SeatHold
from bookings.models import Booking, Ticket, BookingSeat
from seating.utils import generate_default_seat_layout

print("=== Resetting all seats on website to AVAILABLE ===")

# 1. Delete test/dummy tickets and bookings
tickets_deleted = Ticket.objects.all().delete()
booking_seats_deleted = BookingSeat.objects.all().delete()
bookings_deleted = Booking.objects.all().delete()
holds_deleted = SeatHold.objects.all().delete()
print(f"Deleted {tickets_deleted[0]} tickets, {booking_seats_deleted[0]} booking seats, {bookings_deleted[0]} bookings, {holds_deleted[0]} holds.")

# 2. Ensure every single Event has its SeatLayout and all seats generated
for ev in Event.objects.all():
    if not hasattr(ev, 'seat_layout') or ev.seats.count() == 0:
        generate_default_seat_layout(ev)
        print(f"Generated seat layout for: {ev.title}")

# 3. Update ALL seats in the database to AVAILABLE
total_seats = Seat.objects.count()
updated = Seat.objects.all().update(status='AVAILABLE')
print(f"Updated {updated} out of {total_seats} seats to status='AVAILABLE'.")

# 4. Verify counts per event
print("\n--- Event Seating Status Summary ---")
for ev in Event.objects.all():
    avail_count = ev.seats.filter(status='AVAILABLE').count()
    booked_count = ev.seats.filter(status='BOOKED').count()
    total_count = ev.seats.count()
    print(f"Event #{ev.id} '{ev.title}' [{ev.status}]: Total={total_count}, Available={avail_count}, Booked={booked_count}")

# 5. Global checks
avail_global = Seat.objects.filter(status='AVAILABLE').count()
booked_global = Seat.objects.filter(status='BOOKED').count()
print(f"\nGlobal Total Seats: {total_seats}")
print(f"Global Available Seats: {avail_global} ({(avail_global/total_seats*100) if total_seats else 0:.1f}%)")
print(f"Global Booked Seats: {booked_global}")
print("=== Reset complete! All seats on the website are now available ===")
