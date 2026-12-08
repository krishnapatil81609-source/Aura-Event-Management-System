from django import forms
from .models import Booking

class CheckoutForm(forms.ModelForm):
    class Meta:
        model = Booking
        fields = ['billing_name', 'contact_email', 'contact_phone']
        widgets = {
            'billing_name': forms.TextInput(attrs={'placeholder': 'Full Name for ticket ownership', 'class': 'form-input'}),
            'contact_email': forms.EmailInput(attrs={'placeholder': 'Digital pass delivery email address', 'class': 'form-input'}),
            'contact_phone': forms.TextInput(attrs={'placeholder': '+1 (555) 000-0000', 'class': 'form-input'}),
        }

