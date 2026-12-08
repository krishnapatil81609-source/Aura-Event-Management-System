from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver
from django.db import transaction
from events.models import Event
from seating.utils import generate_default_seat_layout


@receiver(pre_save, sender=Event)
def track_event_status_before_save(sender, instance, **kwargs):
    """Keep track of old status so we can detect when an event transitions to APPROVED or PUBLISHED."""
    if instance.id:
        try:
            old_event = Event.objects.filter(id=instance.id).values('status').first()
            instance._previous_status = old_event['status'] if old_event else None
        except Exception:
            instance._previous_status = None
    else:
        instance._previous_status = None


@receiver(post_save, sender=Event)
def auto_generate_and_manage_event_seating(sender, instance, created, **kwargs):
    """
    Guarantees that:
    1. Whenever any new Event is created, its seat layout and all physical/spatial
       seats are automatically generated and all set to AVAILABLE.
    2. Whenever an Event is approved / accepted (status becomes APPROVED or PUBLISHED),
       ensure its seat layout exists, and guarantee ALL its seats are set to AVAILABLE
       with any stale holds cleared.
    """
    old_status = getattr(instance, '_previous_status', None)
    is_now_approved = instance.status in ['APPROVED', 'PUBLISHED']
    status_changed_to_approved = is_now_approved and (old_status not in ['APPROVED', 'PUBLISHED'])

    def _sync_seating():
        try:
            ev = Event.objects.filter(id=instance.id).first()
            if not ev:
                return

            from seating.models import Seat, SeatHold

            # If seat layout does not exist or has 0 seats, generate it
            if not hasattr(ev, 'seat_layout') or ev.seats.count() == 0:
                generate_default_seat_layout(ev)

            # If newly created or status transitioned to approved/accepted:
            if created or status_changed_to_approved:
                ev.seats.exclude(status='AVAILABLE').update(status='AVAILABLE')
                SeatHold.objects.filter(seat__event=ev).delete()
        except Exception:
            pass

    if transaction.get_connection().in_atomic_block:
        transaction.on_commit(_sync_seating)
    else:
        _sync_seating()

