from django import forms
from django.contrib.auth import authenticate
from users.models import User, Notification
from events.models import Event, Category, Venue, TicketTier, EventReview
from seating.models import Seat, SeatLayout
from bookings.models import Booking, Ticket
from core.models import ContactMessage

class AdminLoginForm(forms.Form):
    """Admin credentials login form."""
    username = forms.CharField(
        widget=forms.TextInput(attrs={
            'placeholder': 'Admin Username or Email',
            'class': 'form-input',
            'autofocus': True,
            'required': True
        })
    )
    password = forms.CharField(
        widget=forms.PasswordInput(attrs={
            'placeholder': '••••••••••••',
            'class': 'form-input',
            'required': True
        })
    )


class AdminUserForm(forms.ModelForm):
    """Admin form for creating and updating user accounts."""
    password = forms.CharField(
        required=False,
        help_text="Leave blank when editing to keep existing password.",
        widget=forms.PasswordInput(attrs={'class': 'form-input', 'placeholder': 'Set new password...'})
    )

    class Meta:
        model = User
        fields = [
            'username', 'email', 'first_name', 'last_name', 'phone',
            'is_organizer', 'is_attendee', 'is_verified', 'is_staff', 'is_active',
            'company_name', 'website', 'bio', 'avatar'
        ]
        widgets = {
            'username': forms.TextInput(attrs={'class': 'form-input'}),
            'email': forms.EmailInput(attrs={'class': 'form-input'}),
            'first_name': forms.TextInput(attrs={'class': 'form-input'}),
            'last_name': forms.TextInput(attrs={'class': 'form-input'}),
            'phone': forms.TextInput(attrs={'class': 'form-input'}),
            'company_name': forms.TextInput(attrs={'class': 'form-input'}),
            'website': forms.URLInput(attrs={'class': 'form-input'}),
            'bio': forms.Textarea(attrs={'rows': 3, 'class': 'form-textarea'}),
            'avatar': forms.FileInput(attrs={'class': 'form-file-input'}),
            'is_organizer': forms.CheckboxInput(attrs={'class': 'form-checkbox'}),
            'is_attendee': forms.CheckboxInput(attrs={'class': 'form-checkbox'}),
            'is_verified': forms.CheckboxInput(attrs={'class': 'form-checkbox'}),
            'is_staff': forms.CheckboxInput(attrs={'class': 'form-checkbox'}),
            'is_active': forms.CheckboxInput(attrs={'class': 'form-checkbox'}),
        }

    def save(self, commit=True):
        user = super().save(commit=False)
        password = self.cleaned_data.get('password')
        if password:
            user.set_password(password)
        if commit:
            user.save()
        return user


class AdminEventForm(forms.ModelForm):
    """Admin form for creating and editing events."""
    start_date = forms.DateField(
        widget=forms.DateInput(attrs={'type': 'date', 'class': 'form-input'}),
        input_formats=['%Y-%m-%d']
    )
    start_time = forms.TimeField(
        widget=forms.TimeInput(attrs={'type': 'time', 'class': 'form-input'}),
        input_formats=['%H:%M']
    )
    end_date = forms.DateField(
        widget=forms.DateInput(attrs={'type': 'date', 'class': 'form-input'}),
        input_formats=['%Y-%m-%d']
    )
    end_time = forms.TimeField(
        widget=forms.TimeInput(attrs={'type': 'time', 'class': 'form-input'}),
        input_formats=['%H:%M']
    )
    venue = forms.ModelChoiceField(
        queryset=Venue.objects.all(),
        required=False,
        empty_label="-- Or Select From Saved Venues --",
        widget=forms.Select(attrs={'class': 'form-select', 'id': 'id_venue_select'})
    )
    venue_name = forms.CharField(
        required=False,
        widget=forms.TextInput(attrs={'class': 'form-input', 'placeholder': 'Custom Venue / Location Name', 'id': 'id_venue_name'}),
        help_text="Custom venue name (or pick from list below)"
    )
    venue_address = forms.CharField(
        required=False,
        widget=forms.TextInput(attrs={'class': 'form-input', 'placeholder': 'Physical Street Address', 'id': 'id_venue_address'}),
        help_text="Full street address and landmark"
    )
    venue_city = forms.CharField(
        required=False,
        widget=forms.TextInput(attrs={'class': 'form-input', 'placeholder': 'City / Region', 'id': 'id_venue_city'}),
        help_text="City or area"
    )
    google_maps_url = forms.CharField(
        required=False,
        widget=forms.TextInput(attrs={'class': 'form-input', 'placeholder': 'https://maps.google.com/... or Google Maps share URL', 'id': 'id_google_maps_url'}),
        help_text="Google Maps URL or location link"
    )
    door_time = forms.TimeField(
        required=False,
        widget=forms.TimeInput(attrs={'type': 'time', 'class': 'form-input'})
    )
    age_restriction = forms.CharField(
        required=False,
        initial='All Ages',
        widget=forms.TextInput(attrs={'class': 'form-input'})
    )
    dress_code = forms.CharField(
        required=False,
        initial='Smart Casual',
        widget=forms.TextInput(attrs={'class': 'form-input'})
    )
    total_seats = forms.IntegerField(
        required=False,
        initial=100,
        min_value=1,
        max_value=5000,
        widget=forms.NumberInput(attrs={'class': 'form-input', 'placeholder': 'e.g. 50, 100, 250'}),
        help_text="Exact number of seats to automatically generate on the 3D map"
    )

    class Meta:
        model = Event
        fields = [
            'title', 'slug', 'organizer', 'category', 'venue',
            'short_description', 'description', 'banner_image',
            'start_date', 'start_time', 'end_date', 'end_time', 'door_time',
            'age_restriction', 'dress_code', 'status',
            'is_featured', 'is_trending', 'google_maps_url'
        ]
        widgets = {
            'title': forms.TextInput(attrs={'class': 'form-input'}),
            'slug': forms.TextInput(attrs={'class': 'form-input', 'placeholder': 'unique-event-slug'}),
            'organizer': forms.Select(attrs={'class': 'form-select'}),
            'category': forms.Select(attrs={'class': 'form-select'}),
            'venue': forms.Select(attrs={'class': 'form-select', 'id': 'id_venue_select'}),
            'short_description': forms.TextInput(attrs={'class': 'form-input'}),
            'description': forms.Textarea(attrs={'rows': 5, 'class': 'form-textarea'}),
            'banner_image': forms.FileInput(attrs={'class': 'form-file-input'}),
            'status': forms.Select(attrs={'class': 'form-select'}),
            'is_featured': forms.CheckboxInput(attrs={'class': 'form-checkbox'}),
            'is_trending': forms.CheckboxInput(attrs={'class': 'form-checkbox'}),
            'google_maps_url': forms.TextInput(attrs={'class': 'form-input', 'placeholder': 'https://maps.google.com/...', 'id': 'id_google_maps_url'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if 'venue' in self.fields:
            self.fields['venue'].required = False
        if self.instance and self.instance.pk and self.instance.venue:
            self.fields['venue_name'].initial = self.instance.venue.name
            self.fields['venue_address'].initial = self.instance.venue.address
            self.fields['venue_city'].initial = self.instance.venue.city
            if not self.instance.google_maps_url and self.instance.venue.google_maps_url:
                self.fields['google_maps_url'].initial = self.instance.venue.google_maps_url

    def clean(self):
        cleaned_data = super().clean()
        venue = cleaned_data.get('venue')
        venue_name = (cleaned_data.get('venue_name') or '').strip()
        if not venue and not venue_name:
            raise forms.ValidationError("Please provide a Venue/Location Name or select an existing venue.")
        return cleaned_data


class AdminSeatForm(forms.ModelForm):
    """Admin form for managing individual seat attributes."""
    class Meta:
        model = Seat
        fields = ['tier', 'row_label', 'seat_number', 'status', 'is_accessible']
        widgets = {
            'tier': forms.Select(attrs={'class': 'form-select'}),
            'row_label': forms.TextInput(attrs={'class': 'form-input', 'maxlength': 5}),
            'seat_number': forms.NumberInput(attrs={'class': 'form-input'}),
            'status': forms.Select(attrs={'class': 'form-select'}),
            'is_accessible': forms.CheckboxInput(attrs={'class': 'form-checkbox'}),
        }


class AdminBookingForm(forms.ModelForm):
    """Admin form for updating booking status and billing info."""
    class Meta:
        model = Booking
        fields = [
            'billing_name', 'contact_email', 'contact_phone',
            'payment_status', 'payment_method', 'total_amount', 'service_fee'
        ]
        widgets = {
            'billing_name': forms.TextInput(attrs={'class': 'form-input'}),
            'contact_email': forms.EmailInput(attrs={'class': 'form-input'}),
            'contact_phone': forms.TextInput(attrs={'class': 'form-input'}),
            'payment_status': forms.Select(attrs={'class': 'form-select'}),
            'payment_method': forms.Select(attrs={'class': 'form-select'}),
            'total_amount': forms.NumberInput(attrs={'class': 'form-input', 'step': '0.01'}),
            'service_fee': forms.NumberInput(attrs={'class': 'form-input', 'step': '0.01'}),
        }


class AdminReviewForm(forms.ModelForm):
    """Admin form for moderating and editing reviews."""
    class Meta:
        model = EventReview
        fields = ['rating', 'review_text']
        widgets = {
            'rating': forms.Select(choices=[(i, f"{i} Stars") for i in range(5, 0, -1)], attrs={'class': 'form-select'}),
            'review_text': forms.Textarea(attrs={'rows': 4, 'class': 'form-textarea'}),
        }


class AdminNotificationForm(forms.ModelForm):
    """Admin form for broadcasting or targeting notifications."""
    broadcast_all = forms.BooleanField(
        required=False,
        initial=False,
        help_text="If checked, this notification will be delivered to all active verified users."
    )

    class Meta:
        model = Notification
        fields = ['user', 'title', 'message', 'notification_type', 'link']
        widgets = {
            'user': forms.Select(attrs={'class': 'form-select'}),
            'title': forms.TextInput(attrs={'class': 'form-input', 'placeholder': 'Notification Headline...'}),
            'message': forms.Textarea(attrs={'rows': 3, 'class': 'form-textarea', 'placeholder': 'Detailed message content...'}),
            'notification_type': forms.Select(attrs={'class': 'form-select'}),
            'link': forms.TextInput(attrs={'class': 'form-input', 'placeholder': '/events/example-event/'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['user'].required = False


class AdminContactMessageForm(forms.ModelForm):
    """Admin form for viewing/updating contact inquiries."""
    class Meta:
        model = ContactMessage
        fields = ['name', 'email', 'subject', 'message', 'is_read']
        widgets = {
            'name': forms.TextInput(attrs={'class': 'form-input'}),
            'email': forms.EmailInput(attrs={'class': 'form-input'}),
            'subject': forms.TextInput(attrs={'class': 'form-input'}),
            'message': forms.Textarea(attrs={'rows': 4, 'class': 'form-textarea'}),
            'is_read': forms.CheckboxInput(attrs={'class': 'form-checkbox'}),
        }
