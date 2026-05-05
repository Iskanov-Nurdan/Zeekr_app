from django import forms
from django.contrib.auth.forms import AuthenticationForm

from .models import UserProfile


class UserProfileForm(forms.ModelForm):
    class Meta:
        model = UserProfile
        fields = ["display_name", "language", "country", "notifications_enabled"]
        widgets = {
            "display_name": forms.TextInput(attrs={"placeholder": "Ваше имя"}),
            "language": forms.Select(),
            "country": forms.TextInput(attrs={"placeholder": "Например: Kyrgyzstan"}),
        }


class ZeekrAuthenticationForm(AuthenticationForm):
    username = forms.CharField(
        label="Логин",
        widget=forms.TextInput(attrs={"placeholder": "Введите логин"}),
    )
    password = forms.CharField(
        label="Пароль",
        widget=forms.PasswordInput(attrs={"placeholder": "Введите пароль"}),
    )
