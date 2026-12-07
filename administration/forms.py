from django import forms

from administration.models import DefaultCategory, SystemDefaults


class SystemDefaultsForm(forms.ModelForm):
    class Meta:
        model = SystemDefaults
        fields = (
            "emergency_months",
            "retirement_years",
            "high_interest_threshold_pct",
            "wants_pct",
            "debt_share_pct",
            "inflation_pct",
            "salary_growth_pct",
            "expense_growth_pct",
            "expected_return_pct",
            "post_retirement_return_pct",
        )
        labels = {
            "emergency_months": "Default Emergency Fund Target (Months)",
            "retirement_years": "Default Years in Retirement",
            "high_interest_threshold_pct": "High-Interest Debt Threshold (% p.a.)",
            "wants_pct": "Wants Reserve (% of income)",
            "debt_share_pct": "Surplus to High-Interest Debt (%)",
            "inflation_pct": "Inflation Assumption (% p.a.)",
            "salary_growth_pct": "Salary Growth Assumption (% p.a.)",
            "expense_growth_pct": "Expense Growth Assumption (% p.a.)",
            "expected_return_pct": "Pre-Retirement Expected Return (% p.a.)",
            "post_retirement_return_pct": "Post-Retirement Return (% p.a.)",
        }
        help_texts = {
            "emergency_months": "1 to 24 months of essential expenses.",
            "retirement_years": "5 to 50 drawdown years.",
            "high_interest_threshold_pct": "0% to 100%.",
            "wants_pct": "0% to 60%.",
            "debt_share_pct": "0% to 100%.",
            "inflation_pct": "0% to 30%.",
            "salary_growth_pct": "0% to 30%.",
            "expense_growth_pct": "0% to 30%.",
            "expected_return_pct": "0% to 30%.",
            "post_retirement_return_pct": "0% to 30%.",
        }


class DefaultCategoryForm(forms.ModelForm):
    class Meta:
        model = DefaultCategory
        fields = ("name", "kind", "is_essential")
        labels = {
            "name": "Category Name",
            "kind": "Kind",
            "is_essential": "Essential Expense (used for Emergency Fund baseline)",
        }

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("kind") == DefaultCategory.Kind.INCOME:
            cleaned["is_essential"] = False
        return cleaned
