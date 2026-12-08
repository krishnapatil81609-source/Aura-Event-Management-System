from functools import wraps
from django.shortcuts import redirect, render
from django.contrib import messages
from django.urls import reverse

def admin_required(view_func):
    """
    Decorator for views that checks that the user is logged in and is a staff member
    or superuser, redirecting to the admin login page or showing permission denied if necessary.
    """
    @wraps(view_func)
    def _wrapped_view(request, *args, **kwargs):
        if not request.user.is_authenticated:
            messages.info(request, "Please log in with staff/admin credentials to access the Admin Dashboard.")
            return redirect(f"{reverse('admin_dashboard:login')}?next={request.path}")
        
        if not (request.user.is_superuser and request.user.is_active):
            messages.error(request, "Access Denied: Only the Main Superuser Administrator has access to this executive dashboard.")
            return render(request, 'errors/403.html', {
                'error_title': 'Access Restricted',
                'error_message': "You do not have permission to access the executive admin dashboard. Only the Main Superuser Administrator is authorized."
            }, status=403)
            
        return view_func(request, *args, **kwargs)
    return _wrapped_view
