from decimal import Decimal

from django import forms
from django.utils import timezone

from finance.models import Loan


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


class RepaymentForm(forms.Form):
    amount = forms.DecimalField(
        max_digits=14,
        decimal_places=2,
        min_value=Decimal("0.01"),
        label="Repayment Amount (₹)",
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
