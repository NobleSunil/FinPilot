from decimal import Decimal

from django import forms
from django.contrib.auth.forms import UserCreationForm

from accounts.models import FinancialProfile, User


class RegisterForm(UserCreationForm):
    email = forms.EmailField(required=True)

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("username", "email")

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("An account with this email already exists.")
        return email


class OnboardingForm(forms.Form):
    opening_balance = forms.DecimalField(
        max_digits=14,
        decimal_places=2,
        min_value=Decimal("0.00"),
        initial=Decimal("0.00"),
        label="Opening Balance (₹)",
    )
    risk_level = forms.ChoiceField(
        choices=FinancialProfile.RiskLevel.choices,
        initial=FinancialProfile.RiskLevel.MODERATE,
        label="Risk Comfort Level",
    )
    monthly_salary = forms.DecimalField(
        max_digits=14,
        decimal_places=2,
        min_value=Decimal("0.01"),
        required=False,
        label="Monthly Salary (₹, optional)",
    )


class SettingsForm(forms.Form):
    first_name = forms.CharField(max_length=150, required=False, label="First Name")
    email = forms.EmailField(required=True, label="Email Address")
    risk_level = forms.ChoiceField(
        choices=FinancialProfile.RiskLevel.choices,
        label="Risk Comfort Level",
    )
    opening_balance = forms.DecimalField(
        max_digits=14,
        decimal_places=2,
        min_value=Decimal("0.00"),
        label="Opening Balance (₹)",
    )

    def __init__(self, *args, user=None, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        qs = User.objects.filter(email__iexact=email)
        if self.user is not None:
            qs = qs.exclude(pk=self.user.pk)
        if qs.exists():
            raise forms.ValidationError("Another account already uses this email.")
        return email
