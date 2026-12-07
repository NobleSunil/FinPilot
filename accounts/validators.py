from decimal import Decimal

from django.core.validators import MaxValueValidator, MinValueValidator

PCT_0_100_VALIDATORS = [
    MinValueValidator(Decimal("0.00")),
    MaxValueValidator(Decimal("100.00")),
]
PCT_0_60_VALIDATORS = [
    MinValueValidator(Decimal("0.00")),
    MaxValueValidator(Decimal("60.00")),
]
PCT_0_30_VALIDATORS = [
    MinValueValidator(Decimal("0.00")),
    MaxValueValidator(Decimal("30.00")),
]
EMERGENCY_MONTHS_VALIDATORS = [MinValueValidator(1), MaxValueValidator(24)]
RETIREMENT_YEARS_VALIDATORS = [MinValueValidator(5), MaxValueValidator(50)]

SYSTEM_DEFAULT_PROFILE_FIELDS = (
    "high_interest_threshold_pct",
    "wants_pct",
    "debt_share_pct",
    "inflation_pct",
    "salary_growth_pct",
    "expense_growth_pct",
    "expected_return_pct",
    "post_retirement_return_pct",
    "emergency_months",
    "retirement_years",
)
