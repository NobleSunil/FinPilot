from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import PasswordChangeView
from django.db import transaction
from django.shortcuts import redirect, render
from django.urls import reverse_lazy

from accounts.forms import OnboardingForm, RegisterForm, SettingsForm
from accounts.mixins import OnboardingRequiredMixin, onboarding_required
from accounts.models import FinancialProfile
from finance.models import Category, RecurringItem
from finance.services import seed_default_categories


def landing_view(request):
    return render(request, "landing.html")


def register_view(request):
    if request.method == "POST":
        form = RegisterForm(request.POST)
        if form.is_valid():
            with transaction.atomic():
                user = form.save()
                FinancialProfile.objects.create(user=user)
                seed_default_categories(user)
            login(request, user)
            messages.success(request, "Welcome to FinPilot! Complete your quick setup.")
            return redirect("onboarding")
    else:
        form = RegisterForm()
    return render(request, "accounts/register.html", {"form": form})


@login_required
def onboarding_view(request):
    profile, _ = FinancialProfile.objects.get_or_create(user=request.user)
    if profile.onboarding_completed:
        return redirect("dashboard")

    if request.method == "POST":
        form = OnboardingForm(request.POST)
        if form.is_valid():
            with transaction.atomic():
                profile.opening_balance = form.cleaned_data["opening_balance"]
                profile.risk_level = form.cleaned_data["risk_level"]
                profile.onboarding_completed = True
                profile.save()

                salary = form.cleaned_data.get("monthly_salary")
                if salary:
                    seed_default_categories(request.user)
                    salary_cat, _ = Category.objects.get_or_create(
                        user=request.user,
                        name="Salary",
                        kind=Category.Kind.INCOME,
                    )
                    RecurringItem.objects.create(
                        user=request.user,
                        name="Salary",
                        kind=RecurringItem.Kind.INCOME,
                        amount=salary,
                        category=salary_cat,
                        frequency=RecurringItem.Frequency.MONTHLY,
                        is_active=True,
                    )
            messages.success(request, "Setup complete. Your workspace is ready.")
            return redirect("dashboard")
    else:
        form = OnboardingForm(
            initial={
                "opening_balance": profile.opening_balance,
                "risk_level": profile.risk_level,
            }
        )
    return render(request, "accounts/onboarding.html", {"form": form})


@onboarding_required
def settings_view(request):
    profile, _ = FinancialProfile.objects.get_or_create(user=request.user)
    if request.method == "POST":
        form = SettingsForm(request.POST, user=request.user)
        if form.is_valid():
            with transaction.atomic():
                request.user.first_name = form.cleaned_data["first_name"]
                request.user.email = form.cleaned_data["email"]
                request.user.save(update_fields=["first_name", "email"])

                profile_fields = [
                    "risk_level",
                    "opening_balance",
                    "emergency_months",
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
                ]
                for field_name in profile_fields:
                    setattr(profile, field_name, form.cleaned_data[field_name])
                profile.save(update_fields=profile_fields)
            messages.success(request, "Settings and assumptions saved.")
            return redirect("settings")
    else:
        form = SettingsForm(
            user=request.user,
            initial={
                "first_name": request.user.first_name,
                "email": request.user.email,
                "risk_level": profile.risk_level,
                "opening_balance": profile.opening_balance,
                "emergency_months": profile.emergency_months,
                "high_interest_threshold_pct": profile.high_interest_threshold_pct,
                "wants_pct": profile.wants_pct,
                "debt_share_pct": profile.debt_share_pct,
                "inflation_pct": profile.inflation_pct,
                "salary_growth_pct": profile.salary_growth_pct,
                "expense_growth_pct": profile.expense_growth_pct,
                "expected_return_pct": profile.expected_return_pct,
                "post_retirement_return_pct": profile.post_retirement_return_pct,
                "current_age": profile.current_age,
                "retirement_age": profile.retirement_age,
                "retirement_years": profile.retirement_years,
            },
        )
    return render(request, "accounts/settings.html", {"form": form})


class FinPilotPasswordChangeView(OnboardingRequiredMixin, PasswordChangeView):
    template_name = "accounts/password_change.html"
    success_url = reverse_lazy("settings")

    def form_valid(self, form):
        messages.success(self.request, "Password updated successfully.")
        return super().form_valid(form)
