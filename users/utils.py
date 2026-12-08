import logging
from django.core.mail import send_mail, EmailMultiAlternatives
from django.template.loader import render_to_string
from django.utils.html import strip_tags
from django.conf import settings
from .models import Notification

logger = logging.getLogger(__name__)

def send_otp_email(user, otp, otp_type='EMAIL_VERIFY'):
    """
    Sends a cryptographically secure 6-digit OTP email to the user.
    Handles console fallback and logs any configuration or SMTP issues.
    """
    if otp_type == 'EMAIL_VERIFY':
        subject = "AURA Events — Verify Your Email Address"
        action_name = "Account Verification"
        action_desc = "Thank you for joining AURA. To complete your registration and activate your account, please enter the 6-digit verification code below:"
    elif otp_type == 'PASSWORD_RESET':
        subject = "AURA Events — Password Reset Verification Code"
        action_name = "Password Reset Request"
        action_desc = "We received a request to reset your AURA account password. Enter the 6-digit security code below to proceed with resetting your password:"
    else:
        subject = "AURA Events — Security Verification Code"
        action_name = "Security Verification"
        action_desc = "Your one-time security verification code is provided below:"

    context = {
        'user': user,
        'otp_code': otp.code,
        'action_name': action_name,
        'action_desc': action_desc,
        'expires_in_minutes': 5,
        'site_name': 'AURA Events',
    }

    html_content = f"""
    <!DOCTYPE html>
    <html>
    <head>
      <meta charset="utf-8">
      <style>
        body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; background-color: #F8FAFC; margin: 0; padding: 20px; color: #1E293B; }}
        .email-container {{ max-width: 540px; margin: 0 auto; background: #FFFFFF; border: 1px solid #E2E8F0; border-radius: 12px; padding: 32px; box-shadow: 0 4px 12px rgba(0,0,0,0.05); }}
        .brand-header {{ text-align: center; margin-bottom: 24px; }}
        .brand-title {{ font-size: 24px; font-weight: 800; color: #4F46E5; letter-spacing: -0.5px; margin: 0; }}
        .content-box {{ margin-bottom: 24px; }}
        .otp-box {{ background: #F1F5F9; border: 2px dashed #6366F1; border-radius: 8px; text-align: center; padding: 18px; margin: 24px 0; }}
        .otp-digits {{ font-family: monospace; font-size: 32px; font-weight: 800; color: #4F46E5; letter-spacing: 6px; margin: 0; }}
        .warning-text {{ font-size: 13px; color: #64748B; margin-top: 8px; }}
        .footer {{ font-size: 12px; color: #94A3B8; text-align: center; border-top: 1px solid #E2E8F0; padding-top: 16px; margin-top: 24px; }}
      </style>
    </head>
    <body>
      <div class="email-container">
        <div class="brand-header">
          <h1 class="brand-title">AURA EVENTS</h1>
        </div>
        <div class="content-box">
          <p>Hello <strong>{user.get_display_name()}</strong>,</p>
          <p>{action_desc}</p>
          
          <div class="otp-box">
            <h2 class="otp-digits">{otp.code}</h2>
            <p class="warning-text">Valid for 5 minutes. Do not share this code with anyone.</p>
          </div>

          <p>If you did not request this verification code, you can safely ignore this email.</p>
        </div>
        <div class="footer">
          <p>&copy; 2026 AURA Experiential Events & 3D Spatial Ticketing Systems.<br>Automated security notification.</p>
        </div>
      </div>
    </body>
    </html>
    """

    plain_message = f"""AURA EVENTS — {action_name}

Hello {user.get_display_name()},

{action_desc}

Verification Code: {otp.code}
(Valid for 5 minutes)

If you did not request this code, please ignore this email.

Team AURA
"""

    email_sent = False
    error_detail = None

    try:
        msg = EmailMultiAlternatives(
            subject=subject,
            body=plain_message,
            from_email=settings.DEFAULT_FROM_EMAIL,
            to=[user.email]
        )
        msg.attach_alternative(html_content, "text/html")
        msg.send(fail_silently=False)
        email_sent = True
    except Exception as e:
        logger.error(f"Failed to send HTML OTP email to {user.email}: {e}")
        # Attempt fallback plain send_mail
        try:
            send_mail(
                subject=subject,
                message=plain_message,
                from_email=settings.DEFAULT_FROM_EMAIL,
                recipient_list=[user.email],
                fail_silently=False
            )
            email_sent = True
        except Exception as e2:
            logger.error(f"Fallback plain email send failed to {user.email}: {e2}")
            error_detail = str(e2)

    return email_sent, error_detail
