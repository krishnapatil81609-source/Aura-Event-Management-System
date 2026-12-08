import os
import sys
import django

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'aura_events.settings')
django.setup()

from users.models import User
from events.models import Event, Category, Venue
from seating.models import Seat, SeatHold
from seating.utils import generate_default_seat_layout
from django.utils import timezone
from django.test import Client

org_u = User.objects.filter(is_organizer=True).first()
cat = Category.objects.first()
ven = Venue.objects.first()

Event.objects.filter(slug='live-verification-test-gala').delete()

print("--- Step 1: Creating New Event (Status: PENDING) ---")
ev = Event.objects.create(
    title='Live Verification Test Gala',
    slug='live-verification-test-gala',
    organizer=org_u,
    category=cat,
    venue=ven,
    short_description='Testing full lifecycle',
    description='Validating that all seats are generated and available.',
    event_date=timezone.now() + timezone.timedelta(days=20),
    status='PENDING'
)
generate_default_seat_layout(ev, total_rows=6, seats_per_row=12)

print(f"Created Event '{ev.title}' ID={ev.id}, Status={ev.status}")
total_seats = ev.seats.count()
avail_seats = ev.seats.filter(status='AVAILABLE').count()
print(f"Initial Seats: Total={total_seats}, Available={avail_seats}")
assert total_seats == 96, f"Expected 96 seats, got {total_seats}"
assert avail_seats == 96, f"Expected 96 available, got {avail_seats}"

print("\n--- Step 2: Accepting / Approving Event (Admin Approval) ---")
ev.status = 'APPROVED'
ev.save()
ev.refresh_from_db()

approved_total = ev.seats.count()
approved_avail = ev.seats.filter(status='AVAILABLE').count()
approved_booked = ev.seats.filter(status='BOOKED').count()
print(f"After Approval: Status={ev.status}, Total={approved_total}, Available={approved_avail}, Booked={approved_booked}")
assert approved_total == 96
assert approved_avail == 96
assert approved_booked == 0

print("\n--- Step 3: Checking JSON Seat Map API ---")
client = Client()
res = client.get(f'/seating/api/event/{ev.slug}/map/')
assert res.status_code == 200, f"API returned {res.status_code}"
data = res.json()
api_seats = data.get('seats', [])
api_avail = [s for s in api_seats if s['status'] == 'AVAILABLE']
print(f"API Returned {len(api_seats)} seats, {len(api_avail)} marked AVAILABLE")
assert len(api_seats) == 96
assert len(api_avail) == 96

# Cleanup
ev.delete()
print("\n=== ALL LIFECYCLE CHECKS PASSED PERFECTLY ===")
