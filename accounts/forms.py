from decimal import Decimal

from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db.models import Q

from accounts.models import FinancialProfile, User


class FinPilotAuthenticationForm(AuthenticationForm):
    username = forms.CharField(
        max_length=254,
        label="Username or Email",
        widget=forms.TextInput(attrs={"autofocus": True, "autocomplete": "username"}),
    )

    def clean_username(self):
        identifier = self.cleaned_data.get("username", "").strip()
        if identifier:
            matched = User.objects.filter(
                Q(username__iexact=identifier) | Q(email__iexact=identifier)
            ).first()
            if matched is not None:
                return matched.username
        return identifier


class RegisterForm(UserCreationForm):
    email = forms.EmailField(required=True)

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("username", "email")

    def clean_username(self):
        username = self.cleaned_data["username"].strip()
        if User.objects.filter(username__iexact=username).exists():
            raise forms.ValidationError("This username is already taken.")
        return username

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
    PROFILE_FIELDS = (
        "first_name",
        "email",
        "risk_level",
        "opening_balance",
        "emergency_months",
    )
    ASSUMPTION_FIELDS = (
        "high_interest_threshold_pct",
        "wants_pct",
        "debt_share_pct",
        "inflation_pct",
        "salary_growth_pct",
        "expense_growth_pct",
        "expected_return_pct",
        "post_retirement_return_pct",
        "current_age",
        "retirement_age",
        "retirement_years",
    )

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
    emergency_months = forms.IntegerField(
        min_value=1,
        max_value=24,
        validators=[MinValueValidator(1), MaxValueValidator(24)],
        label="Emergency Fund Target (Months)",
        help_text="Recommended range: 3–12 months of essential expenses.",
    )

    high_interest_threshold_pct = forms.DecimalField(
        max_digits=5,
        decimal_places=2,
        min_value=Decimal("0.00"),
        max_value=Decimal("100.00"),
        label="High-Interest Debt Threshold (% p.a.)",
    )
    wants_pct = forms.DecimalField(
        max_digits=5,
        decimal_places=2,
        min_value=Decimal("0.00"),
        max_value=Decimal("60.00"),
        label="Wants Reserve (% of Income)",
    )
    debt_share_pct = forms.DecimalField(
        max_digits=5,
        decimal_places=2,
        min_value=Decimal("0.00"),
        max_value=Decimal("100.00"),
        label="Extra Debt Share (% of Available)",
    )
    inflation_pct = forms.DecimalField(
        max_digits=5,
        decimal_places=2,
        min_value=Decimal("0.00"),
        max_value=Decimal("30.00"),
        label="Assumed Inflation (% p.a.)",
    )
    salary_growth_pct = forms.DecimalField(
        max_digits=5,
        decimal_places=2,
        min_value=Decimal("0.00"),
        max_value=Decimal("30.00"),
        label="Salary Growth (% p.a.)",
    )
    expense_growth_pct = forms.DecimalField(
        max_digits=5,
        decimal_places=2,
        min_value=Decimal("0.00"),
        max_value=Decimal("30.00"),
        label="Expense Growth (% p.a.)",
    )
    expected_return_pct = forms.DecimalField(
        max_digits=5,
        decimal_places=2,
        min_value=Decimal("0.00"),
        max_value=Decimal("30.00"),
        label="Pre-Retirement Return (% p.a.)",
    )
    post_retirement_return_pct = forms.DecimalField(
        max_digits=5,
        decimal_places=2,
        min_value=Decimal("0.00"),
        max_value=Decimal("30.00"),
        label="Post-Retirement Return (% p.a.)",
    )
    current_age = forms.IntegerField(
        required=False,
        min_value=16,
        max_value=90,
        label="Current Age (optional)",
    )
    retirement_age = forms.IntegerField(
        required=False,
        min_value=30,
        max_value=80,
        label="Target Retirement Age (optional)",
    )
    retirement_years = forms.IntegerField(
        min_value=5,
        max_value=50,
        label="Years in Retirement",
    )

    def __init__(self, *args, user=None, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)

    def profile_bound_fields(self):
        return [self[name] for name in self.PROFILE_FIELDS]

    def assumption_bound_fields(self):
        return [self[name] for name in self.ASSUMPTION_FIELDS]

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        qs = User.objects.filter(email__iexact=email)
        if self.user is not None:
            qs = qs.exclude(pk=self.user.pk)
        if qs.exists():
            raise forms.ValidationError("Another account already uses this email.")
        return email

    def clean(self):
        cleaned = super().clean()
        curr = cleaned.get("current_age")
        ret = cleaned.get("retirement_age")
        if curr is not None and ret is not None and ret <= curr:
            self.add_error("retirement_age", "Retirement age must be greater than current age.")
        return cleaned
