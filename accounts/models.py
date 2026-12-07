from decimal import Decimal

from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from accounts.validators import (
    EMERGENCY_MONTHS_VALIDATORS,
    PCT_0_30_VALIDATORS,
    PCT_0_60_VALIDATORS,
    PCT_0_100_VALIDATORS,
    RETIREMENT_YEARS_VALIDATORS,
)


class User(AbstractUser):
    email = models.EmailField(unique=True)


class FinancialProfile(models.Model):
    class RiskLevel(models.TextChoices):
        CONSERVATIVE = "conservative", "Conservative"
        MODERATE = "moderate", "Moderate"
        AGGRESSIVE = "aggressive", "Aggressive"

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="profile",
    )
    opening_balance = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    risk_level = models.CharField(
        max_length=20,
        choices=RiskLevel.choices,
        default=RiskLevel.MODERATE,
    )
    emergency_months = models.PositiveSmallIntegerField(
        default=6,
        validators=EMERGENCY_MONTHS_VALIDATORS,
    )
    onboarding_completed = models.BooleanField(default=False)

    # Phase 2B editable assumptions
    high_interest_threshold_pct = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal("12.00"),
        validators=PCT_0_100_VALIDATORS,
    )
    wants_pct = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal("20.00"),
        validators=PCT_0_60_VALIDATORS,
    )
    debt_share_pct = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal("60.00"),
        validators=PCT_0_100_VALIDATORS,
    )
    inflation_pct = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal("6.00"),
        validators=PCT_0_30_VALIDATORS,
    )
    salary_growth_pct = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal("6.00"),
        validators=PCT_0_30_VALIDATORS,
    )
    expense_growth_pct = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal("6.00"),
        validators=PCT_0_30_VALIDATORS,
    )
    expected_return_pct = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal("10.00"),
        validators=PCT_0_30_VALIDATORS,
    )
    post_retirement_return_pct = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal("7.00"),
        validators=PCT_0_30_VALIDATORS,
    )
    current_age = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        validators=[MinValueValidator(16), MaxValueValidator(90)],
    )
    retirement_age = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        validators=[MinValueValidator(30), MaxValueValidator(80)],
    )
    retirement_years = models.PositiveSmallIntegerField(
        default=25,
        validators=RETIREMENT_YEARS_VALIDATORS,
    )

    def clean(self) -> None:
        if (
            self.current_age is not None
            and self.retirement_age is not None
            and self.retirement_age <= self.current_age
        ):
            raise ValidationError(
                {"retirement_age": "Retirement age must be greater than current age."}
            )

    def __str__(self) -> str:
        return f"{self.user.username} profile"
