from events.models import Category
from users.models import Notification

def site_context(request):
    """Global template context variables."""
    categories = Category.objects.all()[:8]
    unread_notifications = []
    unread_count = 0

    if request.user.is_authenticated:
        unread_notifications = request.user.notifications.filter(is_read=False)[:5]
        unread_count = request.user.notifications.filter(is_read=False).count()

    return {
        'nav_categories': categories,
        'unread_notifications': unread_notifications,
        'unread_notifications_count': unread_count,
        'site_brand': 'AURA',
        'site_tagline': 'Experiential Events & 3D Spatial Ticketing',
    }
