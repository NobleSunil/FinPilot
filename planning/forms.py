from decimal import Decimal

from django import forms
from django.utils import timezone

from finance.models import Goal, Investment, Loan


class LoanForm(forms.ModelForm):
    class Meta:
        model = Loan
        fields = (
            "name",
            "original_amount",
            "annual_rate",
            "tenure_months",
            "emi_amount",
            "opening_outstanding",
            "tracking_start",
        )
        widgets = {
            "tracking_start": forms.DateInput(attrs={"type": "date"}),
        }
        help_texts = {
            "emi_amount": "Leave blank to auto-calculate the standard EMI.",
            "opening_outstanding": "Leave blank to use the original loan amount.",
        }


class GoalForm(forms.ModelForm):
    class Meta:
        model = Goal
        fields = (
            "name",
            "goal_type",
            "target_amount",
            "target_date",
            "priority",
            "initial_saved",
            "is_active",
        )
        widgets = {
            "target_date": forms.DateInput(attrs={"type": "date"}),
        }
        help_texts = {
            "initial_saved": "Money already saved before tracking (not part of opening balance).",
        }

    def __init__(self, *args, user=None, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)

    def clean(self):
        cleaned = super().clean()
        goal_type = cleaned.get("goal_type")
        is_active = cleaned.get("is_active")
        if self.user and goal_type == Goal.GoalType.EMERGENCY and is_active:
            qs = Goal.objects.filter(
                user=self.user,
                goal_type=Goal.GoalType.EMERGENCY,
                is_active=True,
            )
            if self.instance.pk:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                self.add_error(
                    "goal_type",
                    "You already have an active emergency fund goal.",
                )
        return cleaned


class TransferContributionForm(forms.Form):
    amount = forms.DecimalField(
        max_digits=14,
        decimal_places=2,
        min_value=Decimal("0.01"),
        label="Amount (₹)",
    )
    date = forms.DateField(
        initial=timezone.localdate,
        widget=forms.DateInput(attrs={"type": "date"}),
    )
    description = forms.CharField(
        max_length=200,
        required=False,
        label="Notes (optional)",
    )


class InvestmentForm(forms.ModelForm):
    class Meta:
        model = Investment
        fields = (
            "name",
            "category",
            "expected_return_pct",
            "initial_invested",
            "current_value",
            "started_on",
        )
        widgets = {
            "started_on": forms.DateInput(attrs={"type": "date"}),
        }
        help_texts = {
            "expected_return_pct": (
                "Illustrative editable assumption (never guaranteed); "
                "defaults from category if left blank."
            ),
            "initial_invested": "Amount invested before tracking (not part of opening balance).",
            "current_value": "Optional manual current market/maturity value.",
        }


class NetWorthForecastForm(forms.Form):
    years = forms.IntegerField(min_value=1, max_value=40, initial=20, label="Horizon (Years)")
    monthly_income = forms.DecimalField(
        max_digits=14,
        decimal_places=2,
        min_value=Decimal("0.00"),
        label="Monthly Income (₹)",
    )
    monthly_expense = forms.DecimalField(
        max_digits=14,
        decimal_places=2,
        min_value=Decimal("0.00"),
        label="Monthly Expense (₹)",
    )
    salary_growth_pct = forms.DecimalField(
        max_digits=5,
        decimal_places=2,
        min_value=Decimal("0.00"),
        max_value=Decimal("30.00"),
        label="Income Growth (% p.a.)",
    )
    expense_growth_pct = forms.DecimalField(
        max_digits=5,
        decimal_places=2,
        min_value=Decimal("0.00"),
        max_value=Decimal("30.00"),
        label="Expense Growth (% p.a.)",
    )
    annual_return_pct = forms.DecimalField(
        max_digits=5,
        decimal_places=2,
        min_value=Decimal("0.00"),
        max_value=Decimal("30.00"),
        label="Expected Return (% p.a.)",
    )


class RetirementForecastForm(forms.Form):
    current_age = forms.IntegerField(min_value=16, max_value=90, label="Current Age")
    retirement_age = forms.IntegerField(min_value=30, max_value=80, label="Retirement Age")
    retirement_years = forms.IntegerField(min_value=5, max_value=50, label="Years in Retirement")
    monthly_expense = forms.DecimalField(
        max_digits=14,
        decimal_places=2,
        min_value=Decimal("1.00"),
        label="Current Monthly Expense (₹)",
    )
    inflation_pct = forms.DecimalField(
        max_digits=5,
        decimal_places=2,
        min_value=Decimal("0.00"),
        max_value=Decimal("30.00"),
        label="Inflation (% p.a.)",
    )
    pre_return_pct = forms.DecimalField(
        max_digits=5,
        decimal_places=2,
        min_value=Decimal("0.00"),
        max_value=Decimal("30.00"),
        label="Pre-Retirement Return (%)",
    )
    post_return_pct = forms.DecimalField(
        max_digits=5,
        decimal_places=2,
        min_value=Decimal("0.00"),
        max_value=Decimal("30.00"),
        label="Post-Retirement Return (%)",
    )
    existing_savings = forms.DecimalField(
        max_digits=14,
        decimal_places=2,
        min_value=Decimal("0.00"),
        label="Existing Retirement Savings (₹)",
    )
    monthly_contribution = forms.DecimalField(
        max_digits=14,
        decimal_places=2,
        min_value=Decimal("0.00"),
        label="Monthly Contribution (₹)",
    )

    def clean(self):
        cleaned = super().clean()
        curr = cleaned.get("current_age")
        ret = cleaned.get("retirement_age")
        if curr is not None and ret is not None and ret <= curr:
            self.add_error("retirement_age", "Retirement age must be greater than current age.")
        return cleaned


class InflationCalcForm(forms.Form):
    amount = forms.DecimalField(
        max_digits=14,
        decimal_places=2,
        min_value=Decimal("0.00"),
        initial=Decimal("100000.00"),
        label="Amount Today (₹)",
    )
    inflation_pct = forms.DecimalField(
        max_digits=5,
        decimal_places=2,
        min_value=Decimal("0.00"),
        max_value=Decimal("30.00"),
        label="Inflation (% p.a.)",
    )
    years = forms.IntegerField(min_value=1, max_value=60, initial=10, label="Years Ahead")
