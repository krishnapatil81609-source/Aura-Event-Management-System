from django import forms
from .models import ContactMessage

class ContactMessageForm(forms.ModelForm):
    class Meta:
        model = ContactMessage
        fields = ['name', 'email', 'subject', 'message']
        widgets = {
            'name': forms.TextInput(attrs={
                'placeholder': 'Your Full Name',
                'class': 'form-input',
                'required': True
            }),
            'email': forms.EmailInput(attrs={
                'placeholder': 'your_email@example.com',
                'class': 'form-input',
                'required': True
            }),
            'subject': forms.TextInput(attrs={
                'placeholder': 'Subject / Topic (Optional)',
                'class': 'form-input'
            }),
            'message': forms.Textarea(attrs={
                'rows': 4,
                'placeholder': 'How can we help you? Write your message here...',
                'class': 'form-textarea',
                'required': True
            }),
        }
