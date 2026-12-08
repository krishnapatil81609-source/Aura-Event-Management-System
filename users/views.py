from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth import login, logout, authenticate, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.http import JsonResponse
from django.utils import timezone
from django.conf import settings
from .models import User, OTPVerification, Notification
from .utils import send_otp_email
from .forms import (
    UserRegistrationForm,
    UserLoginForm,
    UserProfileForm,
    OTPVerificationForm,
    PasswordResetRequestForm,
    SetNewPasswordForm,
    CustomPasswordChangeForm,
)

def register_view(request):
    """Handles attendee/organizer registration with real email OTP generation."""
    if request.user.is_authenticated:
        return redirect('core:home')

    if request.method == 'POST':
        form = UserRegistrationForm(request.POST)
        if form.is_valid():
            user = form.save(commit=True)
            
            # Generate secure 6-digit OTP (5-minute expiry)
            otp = OTPVerification.generate_otp(user, otp_type='EMAIL_VERIFY', valid_minutes=5)
            
            # Send real email to user's address
            sent, error = send_otp_email(user, otp, otp_type='EMAIL_VERIFY')
            
            # Store pending user ID in session for verification gating
            request.session['pending_verification_user_id'] = user.id
            
            if sent:
                messages.success(request, f"Account created! We sent a 6-digit verification code to {user.email}.")
            else:
                messages.warning(request, f"Account created! Verification code generated for {user.email}. (Email note: {error or 'Please check email config'})")

            return redirect('users:verify_otp')
        else:
            messages.error(request, "Please correct the errors in the registration form.")
    else:
        form = UserRegistrationForm()

    return render(request, 'users/register.html', {'form': form})


def login_view(request):
    """Handles secure login with unverified email gating."""
    if request.user.is_authenticated:
        return redirect('core:home')

    if request.method == 'POST':
        form = UserLoginForm(request, data=request.POST)
        if form.is_valid():
            user = form.get_user()
            
            # Strict Gating: Unverified users must verify email before logging in
            if not user.is_verified:
                otp = OTPVerification.generate_otp(user, otp_type='EMAIL_VERIFY', valid_minutes=5)
                sent, error = send_otp_email(user, otp, otp_type='EMAIL_VERIFY')
                request.session['pending_verification_user_id'] = user.id
                if sent:
                    messages.warning(request, f"Please verify your email address. A fresh 6-digit code was sent to {user.email}.")
                else:
                    messages.warning(request, f"Please verify your email address. Verification code generated for {user.email}. ({error or 'Delivery notice'})")
                return redirect('users:verify_otp')

            login(request, user, backend='users.backends.EmailOrUsernameModelBackend')
            messages.success(request, f"Welcome back, {user.get_display_name()}!")
            next_url = request.GET.get('next')
            if next_url:
                return redirect(next_url)
            if user.is_organizer:
                return redirect('organizers:dashboard')
            return redirect('core:home')
        else:
            messages.error(request, "Invalid credentials. Please check your username/email and password.")
    else:
        form = UserLoginForm()

    return render(request, 'users/login.html', {'form': form})


def logout_view(request):
    """Safely terminates user session."""
    logout(request)
    messages.info(request, "You have been safely signed out. See you again soon!")
    return redirect('core:home')


def verify_otp_view(request):
    """Verifies 6-digit email OTP and activates user account."""
    # Find user either from active session or pending registration/login session
    user = None
    if request.user.is_authenticated:
        user = request.user
    else:
        pending_id = request.session.get('pending_verification_user_id')
        if pending_id:
            user = User.objects.filter(id=pending_id).first()

    if not user:
        messages.info(request, "Please register or sign in to verify your account.")
        return redirect('users:login')

    if user.is_verified:
        messages.info(request, "Your account is already verified.")
        return redirect('core:home')

    if request.method == 'POST':
        form = OTPVerificationForm(request.POST)
        if form.is_valid():
            code = form.cleaned_data['code'].strip()
            
            otp = OTPVerification.objects.filter(
                user=user,
                otp_type='EMAIL_VERIFY',
                is_used=False
            ).first()

            if otp:
                if otp.is_valid() and otp.code == code:
                    otp.is_used = True
                    otp.save(update_fields=['is_used'])

                    user.is_verified = True
                    user.save(update_fields=['is_verified'])

                    # Log the verified user in safely with explicit backend
                    login(request, user, backend='users.backends.EmailOrUsernameModelBackend')
                    
                    if 'pending_verification_user_id' in request.session:
                        del request.session['pending_verification_user_id']

                    Notification.objects.create(
                        user=user,
                        title="Account Verified 🎉",
                        message="Your email address has been successfully verified. Welcome to AURA!",
                        notification_type='SYSTEM'
                    )

                    messages.success(request, "Email verified successfully! Welcome to AURA.")
                    if user.is_organizer:
                        return redirect('organizers:dashboard')
                    return redirect('core:home')
                else:
                    otp.attempts += 1
                    otp.save(update_fields=['attempts'])
                    
                    if not otp.is_valid():
                        messages.error(request, "This verification code has expired or exceeded maximum attempts. Please click 'Resend Code'.")
                    else:
                        remaining = max(0, 5 - otp.attempts)
                        messages.error(request, f"Incorrect verification code. ({remaining} attempts remaining).")
            else:
                messages.error(request, "No active verification code found. Please click 'Resend Code'.")
        else:
            messages.error(request, "Please enter a valid 6-digit code.")
    else:
        form = OTPVerificationForm()

    return render(request, 'users/verify_otp.html', {
        'form': form,
        'user_email': user.email
    })


def resend_otp_view(request):
    """Regenerates and emails a new OTP code with rate limiting."""
    user = None
    if request.user.is_authenticated:
        user = request.user
    else:
        pending_id = request.session.get('pending_verification_user_id')
        if pending_id:
            user = User.objects.filter(id=pending_id).first()

    if not user:
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return JsonResponse({'status': 'error', 'message': 'Session expired. Please log in again.'}, status=400)
        messages.error(request, "Session expired. Please sign in or register.")
        return redirect('users:login')

    # Rate limiting: check if an OTP was created less than 20 seconds ago
    recent_otp = OTPVerification.objects.filter(
        user=user,
        otp_type='EMAIL_VERIFY',
        created_at__gte=timezone.now() - timezone.timedelta(seconds=20)
    ).first()
    if recent_otp:
        msg = "Please wait a few moments before requesting another code."
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return JsonResponse({'status': 'warning', 'message': msg})
        messages.warning(request, msg)
        return redirect('users:verify_otp')

    otp = OTPVerification.generate_otp(user, otp_type='EMAIL_VERIFY', valid_minutes=5)
    sent, error = send_otp_email(user, otp, otp_type='EMAIL_VERIFY')

    if sent:
        msg = f"A fresh 6-digit verification code has been sent to {user.email}."
    else:
        msg = f"A new code was generated for {user.email}. ({error or 'Delivery notice'})"

    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return JsonResponse({
            'status': 'success' if sent else 'warning',
            'message': msg
        })

    if sent:
        messages.success(request, msg)
    else:
        messages.warning(request, msg)
    return redirect('users:verify_otp')


def forgot_password_view(request):
    """Initiates password reset via email OTP."""
    if request.user.is_authenticated:
        return redirect('core:home')

    if request.method == 'POST':
        form = PasswordResetRequestForm(request.POST)
        if form.is_valid():
            email = form.cleaned_data['email']
            user = User.objects.filter(email__iexact=email).first()
            if user:
                otp = OTPVerification.generate_otp(user, otp_type='PASSWORD_RESET', valid_minutes=5)
                send_otp_email(user, otp, otp_type='PASSWORD_RESET')
                request.session['password_reset_email'] = user.email
                messages.success(request, f"A 6-digit password reset code has been sent to {user.email}.")
                return redirect('users:reset_password')
    else:
        form = PasswordResetRequestForm()

    return render(request, 'users/forgot_password.html', {'form': form})


def reset_password_view(request):
    """Validates password reset OTP and sets new password."""
    email = request.session.get('password_reset_email')
    if not email:
        messages.warning(request, "Please enter your email to request a password reset.")
        return redirect('users:forgot_password')

    user = get_object_or_404(User, email__iexact=email)

    if request.method == 'POST':
        form = SetNewPasswordForm(request.POST)
        if form.is_valid():
            code = form.cleaned_data['code'].strip()
            otp = OTPVerification.objects.filter(
                user=user,
                otp_type='PASSWORD_RESET',
                is_used=False
            ).first()

            if otp and otp.is_valid() and otp.code == code:
                otp.is_used = True
                otp.save(update_fields=['is_used'])

                # Set new password
                user.set_password(form.cleaned_data['password'])
                user.save()

                if 'password_reset_email' in request.session:
                    del request.session['password_reset_email']

                Notification.objects.create(
                    user=user,
                    title="Password Reset Successful 🔒",
                    message="Your account password was updated successfully. If this was not you, contact support immediately.",
                    notification_type='SECURITY'
                )

                messages.success(request, "Your password has been reset successfully! You may now sign in.")
                return redirect('users:login')
            else:
                if otp:
                    otp.attempts += 1
                    otp.save(update_fields=['attempts'])
                messages.error(request, "Invalid or expired password reset code. Please try again.")
    else:
        form = SetNewPasswordForm()

    return render(request, 'users/reset_password.html', {'form': form, 'email': email})


@login_required
def change_password_view(request):
    """Allows authenticated user to update their account password."""
    if request.method == 'POST':
        form = CustomPasswordChangeForm(user=request.user, data=request.POST)
        if form.is_valid():
            request.user.set_password(form.cleaned_data['new_password'])
            request.user.save()
            update_session_auth_hash(request, request.user)

            Notification.objects.create(
                user=request.user,
                title="Password Changed 🔑",
                message="Your password has been changed successfully.",
                notification_type='SECURITY'
            )

            messages.success(request, "Your password has been changed successfully.")
            return redirect('users:profile')
        else:
            messages.error(request, "Please correct the errors in the password change form.")
    else:
        form = CustomPasswordChangeForm(user=request.user)

    return render(request, 'users/change_password.html', {'form': form})


@login_required
def profile_view(request):
    """User account profile and activity metrics."""
    user = request.user
    if request.method == 'POST':
        form = UserProfileForm(request.POST, request.FILES, instance=user)
        if form.is_valid():
            form.save()
            messages.success(request, "Profile details updated successfully.")
            return redirect('users:profile')
        else:
            messages.error(request, "Please fix the errors in your profile form.")
    else:
        form = UserProfileForm(instance=user)

    # Activity stats
    bookings_count = user.bookings.count()
    tickets_count = sum(b.tickets.count() for b in user.bookings.all())
    bookmarks_count = user.bookmarks.count()

    context = {
        'form': form,
        'bookings_count': bookings_count,
        'tickets_count': tickets_count,
        'bookmarks_count': bookmarks_count,
    }
    return render(request, 'users/profile.html', context)


@login_required
def notifications_view(request):
    """In-app notifications inbox."""
    notifications = request.user.notifications.all()
    
    if request.GET.get('action') == 'mark_all_read':
        notifications.update(is_read=True)
        messages.success(request, "All notifications marked as read.")
        return redirect('users:notifications')

    return render(request, 'users/notifications.html', {'notifications': notifications})


@login_required
def mark_notification_read_api(request, notification_id):
    """AJAX endpoint to mark a single notification as read."""
    notification = get_object_or_404(Notification, id=notification_id, user=request.user)
    notification.is_read = True
    notification.save()
    return JsonResponse({'status': 'success', 'unread_count': request.user.unread_notifications_count()})
