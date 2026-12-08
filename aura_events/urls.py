from admin_dashboard import views as admin_views
from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static

urlpatterns = [
    path('admin/', admin.site.urls),
    path('admin-login/', admin_views.admin_login_view, name='admin_login_root'),
    path('dashboard/admin/', include('admin_dashboard.urls', namespace='admin_dashboard')),
    path('', include('core.urls', namespace='core')),
    path('users/', include('users.urls', namespace='users')),
    path('events/', include('events.urls', namespace='events')),
    path('seating/', include('seating.urls', namespace='seating')),
    path('bookings/', include('bookings.urls', namespace='bookings')),
    path('organizer/', include('organizers.urls', namespace='organizers')),
]

# Custom Error Handlers
handler400 = 'core.views.error_400'
handler403 = 'core.views.error_403'
handler404 = 'core.views.error_404'
handler500 = 'core.views.error_500'

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
    urlpatterns += static(settings.STATIC_URL, document_root=settings.STATIC_ROOT)
