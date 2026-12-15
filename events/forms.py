from django import forms
from .models import Event, Venue, TicketTier, EventReview

class EventForm(forms.ModelForm):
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
        widget=forms.TextInput(attrs={
            'placeholder': 'e.g. Royal Mirage Grand Ballroom / Sunset Rooftop',
            'class': 'form-input',
            'id': 'id_venue_name'
        }),
        help_text="Custom venue or event space name"
    )
    venue_address = forms.CharField(
        required=False,
        widget=forms.TextInput(attrs={
            'placeholder': 'e.g. 450 Grand Avenue, 5th Floor',
            'class': 'form-input',
            'id': 'id_venue_address'
        }),
        help_text="Full physical street address or landmark"
    )
    venue_city = forms.CharField(
        required=False,
        widget=forms.TextInput(attrs={
            'placeholder': 'e.g. New York, NY or Mumbai',
            'class': 'form-input',
            'id': 'id_venue_city'
        }),
        help_text="City or metropolitan region"
    )
    google_maps_url = forms.CharField(
        required=False,
        widget=forms.TextInput(attrs={
            'placeholder': 'e.g. https://maps.app.goo.gl/... or paste Google Maps location link',
            'class': 'form-input',
            'id': 'id_google_maps_url'
        }),
        help_text="Google Maps share link or location coordinates for attendees"
    )
    door_time = forms.TimeField(
        required=False,
        widget=forms.TimeInput(attrs={'type': 'time', 'class': 'form-input'})
    )
    age_restriction = forms.CharField(
        required=False,
        initial='All Ages',
        widget=forms.TextInput(attrs={'placeholder': 'e.g. 18+ or All Ages', 'class': 'form-input'})
    )
    dress_code = forms.CharField(
        required=False,
        initial='Smart Casual',
        widget=forms.TextInput(attrs={'placeholder': 'e.g. Cyberpunk Chic / Smart Casual', 'class': 'form-input'})
    )
    total_seats = forms.IntegerField(
        required=False,
        initial=100,
        min_value=1,
        max_value=5000,
        widget=forms.NumberInput(attrs={
            'placeholder': 'e.g. 20, 50, 100, 250',
            'class': 'form-input',
            'id': 'id_total_seats',
            'min': '1',
            'max': '5000'
        }),
        help_text="Exact number of seats to automatically generate on the 3D map"
    )

    class Meta:
        model = Event
        fields = [
            'title', 'category', 'venue', 'short_description', 'description',
            'banner_image', 'start_date', 'start_time', 'end_date', 'end_time', 'door_time',
            'age_restriction', 'dress_code', 'status', 'google_maps_url'
        ]
        widgets = {
            'title': forms.TextInput(attrs={'placeholder': 'e.g. Synthwave Odyssey 2026: Live in Concert', 'class': 'form-input'}),
            'category': forms.Select(attrs={'class': 'form-select'}),
            'venue': forms.Select(attrs={'class': 'form-select', 'id': 'id_venue_select'}),
            'short_description': forms.TextInput(attrs={'placeholder': 'A catchy 1-line overview of the experience', 'class': 'form-input'}),
            'description': forms.Textarea(attrs={'rows': 6, 'placeholder': 'Detailed schedule, artist line-up, special guidelines...', 'class': 'form-textarea'}),
            'banner_image': forms.FileInput(attrs={'class': 'form-file-input'}),
            'age_restriction': forms.TextInput(attrs={'placeholder': 'e.g. 18+ or All Ages', 'class': 'form-input'}),
            'dress_code': forms.TextInput(attrs={'placeholder': 'e.g. Cyberpunk Chic / Smart Casual', 'class': 'form-input'}),
            'status': forms.Select(attrs={'class': 'form-select'}),
            'google_maps_url': forms.TextInput(attrs={'placeholder': 'e.g. https://maps.app.goo.gl/... or paste Google Maps location link', 'class': 'form-input', 'id': 'id_google_maps_url'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if 'status' in self.fields:
            self.fields['status'].required = False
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
            raise forms.ValidationError("Please provide a Venue/Location Name or select a venue from the list.")
        return cleaned_data


class TicketTierForm(forms.ModelForm):
    class Meta:
        model = TicketTier
        fields = ['name', 'tier_type', 'price', 'capacity', 'description', 'color_code']
        widgets = {
            'name': forms.TextInput(attrs={'placeholder': 'Tier Name (e.g. VIP Backstage)', 'class': 'form-input'}),
            'tier_type': forms.Select(attrs={'class': 'form-select'}),
            'price': forms.NumberInput(attrs={'placeholder': '99.00', 'class': 'form-input', 'step': '0.01'}),
            'capacity': forms.NumberInput(attrs={'placeholder': '100', 'class': 'form-input'}),
            'description': forms.TextInput(attrs={'placeholder': 'Perks: Fast-track entry + lounge access', 'class': 'form-input'}),
            'color_code': forms.TextInput(attrs={'type': 'color', 'class': 'form-color-input'}),
        }


class EventReviewForm(forms.ModelForm):
    class Meta:
        model = EventReview
        fields = ['rating', 'review_text']
        widgets = {
            'rating': forms.Select(choices=[(i, f"{i} Stars - {'Outstanding' if i==5 else 'Good' if i>=3 else 'Poor'}") for i in range(5, 0, -1)], attrs={'class': 'form-select'}),
            'review_text': forms.Textarea(attrs={'rows': 3, 'placeholder': 'Share your experience with other attendees...', 'class': 'form-textarea'}),
        }
