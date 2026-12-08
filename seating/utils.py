import string
from decimal import Decimal
from .models import SeatLayout, Seat
from events.models import TicketTier

def compute_row_distribution(total_seats):
    """
    Computes an aesthetically balanced distribution of seats across rows
    matching the existing PD8 amphitheatre structure.

    Returns a list of integers representing the seat count in each row from front (Row A) to back.
    The sum of the returned list is mathematically guaranteed to equal total_seats.
    """
    total_seats = int(total_seats)
    if total_seats <= 0:
        return []

    if total_seats <= 6:
        num_rows = 1
    elif total_seats <= 12:
        num_rows = 2
    elif total_seats <= 24:
        # e.g. 20 seats -> 2 rows of 10
        if total_seats % 10 == 0:
            num_rows = total_seats // 10
        elif total_seats % 8 == 0:
            num_rows = total_seats // 8
        elif total_seats % 2 == 0 and total_seats // 2 <= 12:
            num_rows = 2
        else:
            num_rows = max(2, round(total_seats / 10))
    elif total_seats <= 60:
        # e.g. 50 seats -> 5 rows of 10
        if total_seats % 10 == 0:
            num_rows = total_seats // 10
        elif total_seats % 12 == 0:
            num_rows = total_seats // 12
        elif total_seats % 8 == 0:
            num_rows = total_seats // 8
        else:
            num_rows = max(3, round(total_seats / 10))
    elif total_seats <= 140:
        # e.g. 100 seats -> 10 rows of 10; 72 -> 6 rows of 12; 128 -> 8 rows of 16
        if total_seats % 10 == 0 and 8 <= total_seats // 10 <= 14:
            num_rows = total_seats // 10
        elif total_seats % 12 == 0 and 6 <= total_seats // 12 <= 14:
            num_rows = total_seats // 12
        elif total_seats % 16 == 0 and 6 <= total_seats // 16 <= 12:
            num_rows = total_seats // 16
        else:
            num_rows = max(4, round(total_seats / 12))
    elif total_seats <= 300:
        # e.g. 250 seats -> 16 rows (or 15 rows)
        if total_seats % 16 == 0:
            num_rows = total_seats // 16
        elif total_seats % 15 == 0 and 10 <= total_seats // 15 <= 20:
            num_rows = total_seats // 15
        elif total_seats % 14 == 0 and 10 <= total_seats // 14 <= 20:
            num_rows = total_seats // 14
        else:
            num_rows = max(8, round(total_seats / 16))
    else:
        # Larger capacities (> 300)
        target_per_row = min(24, max(16, round((total_seats ** 0.5) * 1.1)))
        num_rows = max(10, round(total_seats / target_per_row))

    num_rows = max(1, min(num_rows, total_seats))
    base_count = total_seats // num_rows
    remainder = total_seats % num_rows

    # Amphitheatre expansion: extra seats distributed toward back rows
    row_counts = [base_count] * num_rows
    for i in range(remainder):
        row_counts[num_rows - 1 - i] += 1

    return row_counts


def generate_default_seat_layout(event, total_seats=None, total_rows=None, seats_per_row=None):
    """
    Constructs a complete, realistic amphitheatre seat grid for an event of any capacity.
    Dynamically maps tiers across rows from front to back:
    - Front rows: VIP
    - Middle rows: Premium
    - Back rows: Standard / Economy
    Every single generated seat starts as AVAILABLE.

    If total_seats is given, generates EXACTLY that number of seats.
    If total_rows and seats_per_row are provided without total_seats, preserves fixed grid dimensions.
    """
    # Determine requested seat count and dimensions
    if total_seats is not None and int(total_seats) > 0:
        row_counts = compute_row_distribution(total_seats)
        computed_total_rows = len(row_counts)
        computed_seats_per_row = max(row_counts) if row_counts else 10
        requested_seat_count = int(total_seats)
        has_specific_request = True
    elif total_rows is not None and seats_per_row is not None:
        computed_total_rows = int(total_rows)
        computed_seats_per_row = int(seats_per_row)
        row_counts = [computed_seats_per_row] * computed_total_rows
        requested_seat_count = computed_total_rows * computed_seats_per_row
        has_specific_request = True
    else:
        computed_total_rows = 8
        computed_seats_per_row = 12
        row_counts = [12] * 8
        requested_seat_count = 96
        has_specific_request = False

    layout, created = SeatLayout.objects.get_or_create(
        event=event,
        defaults={
            'layout_name': f"{event.venue.name} Stage Configuration",
            'total_rows': computed_total_rows,
            'seats_per_row': computed_seats_per_row,
            'stage_curvature': 0.15
        }
    )

    current_seat_count = layout.seats.count()

    # If layout already has seats:
    if current_seat_count > 0:
        # If there are booked seats, never wipe them out
        if layout.seats.filter(status='BOOKED').exists():
            return layout
        # If no specific dimensions/total were requested and seats already exist, keep them
        if not has_specific_request:
            return layout
        # If the seat count already matches the specific request, keep them
        if current_seat_count == requested_seat_count and layout.total_rows == computed_total_rows and layout.seats_per_row == computed_seats_per_row:
            return layout
        # Otherwise, reconfigure the layout and recreate seats to match the request
        layout.total_rows = computed_total_rows
        layout.seats_per_row = computed_seats_per_row
        layout.save(update_fields=['total_rows', 'seats_per_row'])
        layout.seats.all().delete()
    else:
        if layout.total_rows != computed_total_rows or layout.seats_per_row != computed_seats_per_row:
            layout.total_rows = computed_total_rows
            layout.seats_per_row = computed_seats_per_row
            layout.save(update_fields=['total_rows', 'seats_per_row'])

    # Get tiers for event
    event_tiers = list(event.tiers.filter(is_active=True).order_by('-price'))
    total_seat_count = sum(row_counts)

    if not event_tiers:
        # Create standard 3 tiers if none exist, proportioned to total_seats
        vip_cap = max(1, total_seat_count // 4)
        prem_cap = max(1, total_seat_count // 3)
        std_cap = max(1, total_seat_count - vip_cap - prem_cap)

        vip_tier = TicketTier.objects.create(
            event=event,
            name="VIP Front Row",
            tier_type='VIP',
            price=Decimal('0.00'),
            capacity=vip_cap,
            color_code='#8B5CF6'
        )
        premium_tier = TicketTier.objects.create(
            event=event,
            name="Premium Center",
            tier_type='PREMIUM',
            price=Decimal('0.00'),
            capacity=prem_cap,
            color_code='#3B82F6'
        )
        standard_tier = TicketTier.objects.create(
            event=event,
            name="Standard Stalls",
            tier_type='STANDARD',
            price=Decimal('0.00'),
            capacity=std_cap,
            color_code='#10B981'
        )
        event_tiers = [vip_tier, premium_tier, standard_tier]

    # Generate seats if empty
    if layout.seats.count() == 0:
        seats_to_create = []
        num_tiers = len(event_tiers)
        tier_seat_counts = {t.id: 0 for t in event_tiers}

        for r_idx, row_seats in enumerate(row_counts):
            # Generate alphabetical row label (A, B, C ... Z, AA, AB ...)
            if r_idx < 26:
                r_label = chr(65 + r_idx)
            else:
                first_letter = chr(65 + (r_idx // 26) - 1)
                second_letter = chr(65 + (r_idx % 26))
                r_label = f"{first_letter}{second_letter}"

            # Dynamically map tier based on row depth
            tier_idx = min(int((r_idx / computed_total_rows) * num_tiers), num_tiers - 1)
            tier = event_tiers[tier_idx]
            tier_seat_counts[tier.id] += row_seats

            for c_idx in range(1, row_seats + 1):
                # Mark accessible seats at outer ends of row 3 and 4
                is_accessible = (r_idx in [2, 3] and (c_idx == 1 or c_idx == row_seats))

                seat = Seat(
                    event=event,
                    layout=layout,
                    tier=tier,
                    row_label=r_label,
                    seat_number=c_idx,
                    seat_label=f"{r_label}{c_idx}",
                    grid_row=r_idx,
                    grid_col=c_idx - 1,
                    status='AVAILABLE',
                    is_accessible=is_accessible
                )
                seats_to_create.append(seat)

        Seat.objects.bulk_create(seats_to_create)

        # Synchronize tier capacities to match generated seat distribution
        for tier in event_tiers:
            assigned = tier_seat_counts.get(tier.id, 0)
            if tier.capacity != assigned:
                tier.capacity = assigned
                tier.save(update_fields=['capacity'])

    return layout


def recommend_best_seats(event, count=2, max_tier_type=None):
    """
    Algorithmic Seat Optimization:
    Scores seats based on distance to stage center and row proximity.
    """
    layout = getattr(event, 'seat_layout', None)
    if not layout:
        return []

    layout.clean_expired_holds()
    available_seats = list(layout.seats.filter(status='AVAILABLE').select_related('tier'))

    if not available_seats:
        return []

    center_col = (layout.seats_per_row - 1) / 2.0

    if max_tier_type:
        available_seats = [s for s in available_seats if s.tier.tier_type == max_tier_type] or available_seats

    rows_dict = {}
    for s in available_seats:
        rows_dict.setdefault(s.grid_row, []).append(s)

    best_group = []
    best_score = float('inf')

    for r_idx, row_seats in rows_dict.items():
        row_seats.sort(key=lambda s: s.grid_col)
        for i in range(len(row_seats) - count + 1):
            subset = row_seats[i:i+count]
            cols = [s.grid_col for s in subset]
            if cols[-1] - cols[0] == count - 1:
                avg_col_dist = abs(sum(cols)/len(cols) - center_col)
                score = (r_idx * 2.5) + (avg_col_dist * 1.5)
                if score < best_score:
                    best_score = score
                    best_group = subset

    if not best_group:
        available_seats.sort(key=lambda s: (s.grid_row * 2.5) + (abs(s.grid_col - center_col) * 1.5))
        best_group = available_seats[:count]

    return [s.id for s in best_group]
