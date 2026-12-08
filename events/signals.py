from django.db.models.signals import post_save
from django.dispatch import receiver
from .models import Event

@receiver(post_save, sender=Event)
def auto_create_event_seat_inventory(sender, instance, created, **kwargs):
    """
    Guarantees that every event created on the platform automatically has its own
    independent seat inventory with all seats initially set to AVAILABLE.
    """
    if created and not getattr(instance, '_skip_auto_seat_layout', False):
        from seating.utils import generate_default_seat_layout
        if not hasattr(instance, 'seat_layout') or instance.seats.count() == 0:
            req_seats = getattr(instance, '_requested_total_seats', None)
            if req_seats:
                generate_default_seat_layout(instance, total_seats=req_seats)
            else:
                generate_default_seat_layout(instance, total_rows=6, seats_per_row=12)
            instance.seats.all().update(status='AVAILABLE')
