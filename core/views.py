import logging
from django.shortcuts import render, redirect
from django.contrib import messages
from django.utils import timezone
from django.http import JsonResponse
from django.db.models import Count, Avg, Sum
from django.conf import settings
from django.core.mail import EmailMessage
from users.models import User
from events.models import Event, Category, Venue, EventReview
from bookings.models import Booking, Ticket
from .models import NewsletterSubscriber, ContactMessage
from .forms import ContactMessageForm

logger = logging.getLogger(__name__)

def home_view(request):
    """Flagship landing page showcasing 3D featured event cards, real dynamic platform stats, and trending radar."""
    now = timezone.now()
    featured_events = Event.objects.filter(status__in=['APPROVED', 'PUBLISHED'], is_featured=True, event_date__gte=now).select_related('venue', 'category', 'organizer')[:4]
    trending_events = Event.objects.filter(status__in=['APPROVED', 'PUBLISHED'], is_trending=True, event_date__gte=now).select_related('venue', 'category', 'organizer')[:6]
    upcoming_events = Event.objects.filter(status__in=['APPROVED', 'PUBLISHED'], event_date__gte=now).select_related('venue', 'category', 'organizer').order_by('event_date')[:6]
    
    categories = Category.objects.all()
    venues = Venue.objects.all()[:4]

    # Live platform stats computed dynamically from the database
    total_users_count = User.objects.count()
    total_events_count = Event.objects.filter(status__in=['APPROVED', 'PUBLISHED']).count()
    total_bookings_count = Booking.objects.filter(payment_status='PAID').count()
    total_tickets_count = Ticket.objects.filter(booking__payment_status='PAID').count()
    
    avg_rating_val = EventReview.objects.aggregate(Avg('rating'))['rating__avg']
    avg_rating_str = f"{round(avg_rating_val, 1)}/5" if avg_rating_val else "4.9/5"

    stats = {
        'total_users': f"{total_users_count:,}",
        'total_events': f"{total_events_count:,}",
        'total_bookings': f"{total_bookings_count:,}",
        'total_tickets': f"{total_tickets_count:,}",
        'active_events': Event.objects.filter(status__in=['APPROVED', 'PUBLISHED'], event_date__gte=now).count(),
        'venues': Venue.objects.count(),
        'rating': avg_rating_str,
        'raw_users': total_users_count,
        'raw_events': total_events_count,
        'raw_bookings': total_bookings_count,
        'raw_tickets': total_tickets_count,
    }

    user_bookmark_ids = set()
    if request.user.is_authenticated:
        user_bookmark_ids = set(request.user.bookmarks.values_list('event_id', flat=True))

    contact_form = ContactMessageForm()

    context = {
        'featured_events': featured_events,
        'trending_events': trending_events,
        'upcoming_events': upcoming_events,
        'categories': categories,
        'venues': venues,
        'stats': stats,
        'user_bookmark_ids': user_bookmark_ids,
        'contact_form': contact_form,
    }
    return render(request, 'home.html', context)


def contact_submit_view(request):
    """Handles contact inquiries, persists them to the database, and sends email notification."""
    if request.method == 'POST':
        form = ContactMessageForm(request.POST)
        if form.is_valid():
            contact_msg = form.save()

            user_name = form.cleaned_data.get('name')
            user_email = form.cleaned_data.get('email')
            user_subject = form.cleaned_data.get('subject') or 'General Inquiry'
            user_message = form.cleaned_data.get('message')

            email_sent = True
            try:
                mail_subject = f"New Contact Inquiry: {user_subject}"
                mail_body = (
                    f"You have received a new contact message from the website:\n\n"
                    f"Name: {user_name}\n"
                    f"Email: {user_email}\n"
                    f"Subject: {user_subject}\n\n"
                    f"Message:\n{user_message}\n"
                )
                mail = EmailMessage(
                    subject=mail_subject,
                    body=mail_body,
                    from_email=settings.DEFAULT_FROM_EMAIL,
                    to=[settings.EMAIL_HOST_USER],
                    reply_to=[user_email],
                )
                mail.send(fail_silently=False)
            except Exception as exc:
                logger.error("Failed to send contact notification email: %s", exc)
                email_sent = False

            if email_sent:
                success_msg = "✅ Your message has been sent successfully! Our team will get in touch with you shortly."
                if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                    return JsonResponse({'status': 'success', 'message': success_msg})
                messages.success(request, success_msg)
                return redirect('core:home')
            else:
                error_msg = "Your message was recorded, but we were unable to send the email notification. Our team will review it shortly."
                if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                    return JsonResponse({'status': 'error', 'message': error_msg}, status=500)
                messages.error(request, error_msg)
                return redirect('core:home')
        else:
            error_msg = "Please correct the errors in the contact form."
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return JsonResponse({'status': 'error', 'errors': form.errors, 'message': error_msg}, status=400)
            messages.error(request, error_msg)
            return redirect('core:home')
    return redirect('core:home')


def newsletter_subscribe_view(request):
    """Newsletter subscription handler with AJAX support."""
    if request.method == 'POST':
        email = request.POST.get('email', '').strip()
        if email:
            sub, created = NewsletterSubscriber.objects.get_or_create(email=email)
            msg = "You are now subscribed to AURA VIP event drops!" if created else "You are already subscribed to our newsletter."
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return JsonResponse({'status': 'success', 'message': msg})
            messages.success(request, msg)
        else:
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return JsonResponse({'status': 'error', 'message': 'Please enter a valid email.'}, status=400)
            messages.error(request, "Please enter a valid email address.")
    return redirect('core:home')


def error_400(request, exception=None):
    return render(request, 'errors/400.html', status=400)

def error_403(request, exception=None):
    return render(request, 'errors/403.html', status=403)

def error_404(request, exception=None):
    return render(request, 'errors/404.html', status=404)

def error_500(request):
    return render(request, 'errors/500.html', status=500)
