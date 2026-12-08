from django.shortcuts import render, get_object_or_404, redirect
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.http import JsonResponse, Http404
from django.db.models import Q, Min, Max
from django.core.paginator import Paginator
from django.utils import timezone
from .models import Event, Category, Venue, EventBookmark, EventReview
from .forms import EventReviewForm

def event_list_view(request):
    """Browse events with multi-criteria filtering, live search, and sorting."""
    events = Event.objects.filter(status__in=['APPROVED', 'PUBLISHED']).select_related('category', 'venue', 'organizer').prefetch_related('tiers')

    # Query Filters
    query = request.GET.get('q', '').strip()
    category_slug = request.GET.get('category', '').strip()
    venue_id = request.GET.get('venue', '').strip()
    date_filter = request.GET.get('date', '').strip()
    sort = request.GET.get('sort', 'upcoming')

    if query:
        events = events.filter(
            Q(title__icontains=query) |
            Q(short_description__icontains=query) |
            Q(description__icontains=query) |
            Q(venue__name__icontains=query) |
            Q(venue__city__icontains=query) |
            Q(category__name__icontains=query)
        )

    if category_slug:
        events = events.filter(category__slug=category_slug)

    if venue_id:
        events = events.filter(venue_id=venue_id)

    # Date filters
    now = timezone.now()
    if date_filter == 'today':
        events = events.filter(event_date__date=now.date())
    elif date_filter == 'this_week':
        week_end = now + timezone.timedelta(days=7)
        events = events.filter(event_date__range=[now, week_end])
    elif date_filter == 'this_month':
        month_end = now + timezone.timedelta(days=30)
        events = events.filter(event_date__range=[now, month_end])
    else:
        # Default upcoming only
        events = events.filter(event_date__gte=now)

    # Sorting
    if sort == 'upcoming':
        events = events.order_by('event_date')
    elif sort == 'popular':
        events = events.order_by('-is_featured', '-is_trending', 'event_date')
    elif sort == 'newest':
        events = events.order_by('-created_at')

    # Pagination
    paginator = Paginator(events, 9)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)

    # User Bookmarked Event IDs
    user_bookmark_ids = set()
    if request.user.is_authenticated:
        user_bookmark_ids = set(request.user.bookmarks.values_list('event_id', flat=True))

    categories = Category.objects.all()
    venues = Venue.objects.all()

    context = {
        'events': page_obj,
        'categories': categories,
        'venues': venues,
        'selected_category': category_slug,
        'selected_date': date_filter,
        'selected_sort': sort,
        'query': query,
        'user_bookmark_ids': user_bookmark_ids,
        'total_count': paginator.count,
    }
    return render(request, 'events/event_list.html', context)


def event_detail_view(request, slug):
    """Comprehensive Event Detail Showcase with dynamic 5-star rating matrix."""
    event = get_object_or_404(
        Event.objects.select_related('organizer', 'venue', 'category').prefetch_related('tiers', 'reviews__user'),
        slug=slug
    )

    # Ensure unapproved events are not visible to the general public
    if event.status not in ['APPROVED', 'PUBLISHED']:
        if not (request.user.is_authenticated and (request.user.is_staff or request.user.is_superuser or request.user == event.organizer)):
            raise Http404("Event not found or pending admin approval.")

    is_bookmarked = False
    if request.user.is_authenticated:
        is_bookmarked = request.user.bookmarks.filter(event=event).exists()

    all_reviews = event.reviews.select_related('user').order_by('-created_at')
    total_reviews = all_reviews.count()

    # Calculate 1 to 5 Star Distribution Breakdown
    star_counts = {5: 0, 4: 0, 3: 0, 2: 0, 1: 0}
    for r in all_reviews:
        if r.rating in star_counts:
            star_counts[r.rating] += 1

    star_breakdown = []
    for star in [5, 4, 3, 2, 1]:
        cnt = star_counts[star]
        pct = round((cnt / total_reviews * 100), 1) if total_reviews > 0 else 0.0
        star_breakdown.append({
            'star': star,
            'count': cnt,
            'percent': pct
        })

    user_review = None
    if request.user.is_authenticated:
        user_review = all_reviews.filter(user=request.user).first()

    review_form = EventReviewForm(instance=user_review) if user_review else EventReviewForm()
    similar_events = Event.objects.filter(
        category=event.category,
        status__in=['APPROVED', 'PUBLISHED']
    ).exclude(id=event.id)[:3]

    context = {
        'event': event,
        'tiers': event.tiers.filter(is_active=True),
        'reviews': all_reviews[:12],
        'total_reviews': total_reviews,
        'star_breakdown': star_breakdown,
        'user_review': user_review,
        'review_form': review_form,
        'is_bookmarked': is_bookmarked,
        'similar_events': similar_events,
    }
    return render(request, 'events/event_detail.html', context)


@login_required
def toggle_bookmark_api(request, event_id):
    """AJAX Favorite/Bookmark toggle with instant DB update."""
    event = get_object_or_404(Event, id=event_id)
    bookmark, created = EventBookmark.objects.get_or_create(user=request.user, event=event)
    
    if not created:
        bookmark.delete()
        bookmarked = False
        message = f"Removed '{event.title}' from your saved events."
    else:
        bookmarked = True
        message = f"Saved '{event.title}' to your bookmarks!"

    return JsonResponse({
        'status': 'success',
        'bookmarked': bookmarked,
        'message': message
    })


@login_required
def submit_review_view(request, slug):
    """Post or update an event 1-5 star review."""
    event = get_object_or_404(Event, slug=slug)
    if request.method == 'POST':
        user_review = EventReview.objects.filter(user=request.user, event=event).first()
        form = EventReviewForm(request.POST, instance=user_review)
        if form.is_valid():
            review = form.save(commit=False)
            review.user = request.user
            review.event = event
            review.save()

            msg = "⭐ Thank you for rating this experience!" if not user_review else "⭐ Your rating & review have been updated!"
            messages.success(request, msg)
        else:
            messages.error(request, "Please choose a valid rating (1 to 5 stars) and write your review.")
    return redirect('events:detail', slug=event.slug)
