from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone

from planning.calculators.loans import emi as calculate_emi
from planning.investment_info import EXPECTED_RETURNS


class Category(models.Model):
    class Kind(models.TextChoices):
        INCOME = "income", "Income"
        EXPENSE = "expense", "Expense"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="categories",
    )
    name = models.CharField(max_length=100)
    kind = models.CharField(max_length=10, choices=Kind.choices)
    is_essential = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "name", "kind"],
                name="unique_user_category_name_kind",
            ),
        ]
        ordering = ["kind", "name"]
        verbose_name_plural = "categories"

    def __str__(self) -> str:
        return f"{self.name} ({self.get_kind_display()})"


class Loan(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="loans",
    )
    name = models.CharField(max_length=120)
    original_amount = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    annual_rate = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.00")), MaxValueValidator(Decimal("100.00"))],
    )
    tenure_months = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    emi_amount = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        blank=True,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    opening_outstanding = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        blank=True,
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    tracking_start = models.DateField(default=timezone.localdate)

    class Meta:
        ordering = ["name", "id"]

    def clean(self) -> None:
        if self.emi_amount is None and self.original_amount and self.tenure_months:
            rate = self.annual_rate if self.annual_rate is not None else Decimal("0.00")
            self.emi_amount = calculate_emi(self.original_amount, rate, self.tenure_months)
        if self.opening_outstanding is None and self.original_amount is not None:
            self.opening_outstanding = self.original_amount

    def save(self, *args, **kwargs) -> None:
        if self.emi_amount is None and self.original_amount and self.tenure_months:
            rate = self.annual_rate if self.annual_rate is not None else Decimal("0.00")
            self.emi_amount = calculate_emi(self.original_amount, rate, self.tenure_months)
        if self.opening_outstanding is None and self.original_amount is not None:
            self.opening_outstanding = self.original_amount
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return self.name


class Goal(models.Model):
    class GoalType(models.TextChoices):
        GENERAL = "general", "General"
        EMERGENCY = "emergency", "Emergency Fund"
        VEHICLE = "vehicle", "Vehicle"
        HOUSE = "house", "House"
        EDUCATION = "education", "Education"
        TRAVEL = "travel", "Travel"
        BUSINESS = "business", "Business"
        OTHER = "other", "Other"

    class Priority(models.IntegerChoices):
        HIGH = 1, "High"
        MEDIUM = 2, "Medium"
        LOW = 3, "Low"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="goals",
    )
    name = models.CharField(max_length=120)
    goal_type = models.CharField(
        max_length=20,
        choices=GoalType.choices,
        default=GoalType.GENERAL,
    )
    target_amount = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    target_date = models.DateField(null=True, blank=True)
    priority = models.PositiveSmallIntegerField(
        choices=Priority.choices,
        default=Priority.MEDIUM,
        validators=[MinValueValidator(1), MaxValueValidator(3)],
    )
    initial_saved = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user"],
                condition=Q(goal_type="emergency", is_active=True),
                name="unique_active_emergency_goal_per_user",
            ),
        ]
        ordering = ["priority", "name", "id"]

    def clean(self) -> None:
        if (
            self.user_id
            and self.goal_type == self.GoalType.EMERGENCY
            and self.is_active
        ):
            qs = Goal.objects.filter(
                user_id=self.user_id,
                goal_type=self.GoalType.EMERGENCY,
                is_active=True,
            )
            if self.pk:
                qs = qs.exclude(pk=self.pk)
            if qs.exists():
                raise ValidationError(
                    {"goal_type": "You can have at most one active emergency fund goal."}
                )

    def __str__(self) -> str:
        return self.name


class Investment(models.Model):
    class CategoryChoice(models.TextChoices):
        FD = "FD", "Fixed Deposit (FD)"
        RD = "RD", "Recurring Deposit (RD)"
        MF = "MF", "Mutual Funds (MF)"
        INDEX = "INDEX", "Index Funds"
        PPF = "PPF", "Public Provident Fund (PPF)"
        GSEC = "GSEC", "Government Securities (G-Sec)"
        NPS = "NPS", "National Pension System (NPS)"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="investments",
    )
    name = models.CharField(max_length=120)
    category = models.CharField(max_length=10, choices=CategoryChoice.choices)
    expected_return_pct = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        blank=True,
        validators=[MinValueValidator(Decimal("0.00")), MaxValueValidator(Decimal("100.00"))],
    )
    initial_invested = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    current_value = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    started_on = models.DateField(default=timezone.localdate)

    class Meta:
        ordering = ["name", "id"]

    def clean(self) -> None:
        if self.expected_return_pct is None and self.category:
            self.expected_return_pct = EXPECTED_RETURNS.get(self.category, Decimal("8.00"))

    def save(self, *args, **kwargs) -> None:
        if self.expected_return_pct is None and self.category:
            self.expected_return_pct = EXPECTED_RETURNS.get(self.category, Decimal("8.00"))
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return f"{self.name} ({self.category})"


class Transaction(models.Model):
    class Kind(models.TextChoices):
        INCOME = "income", "Income"
        EXPENSE = "expense", "Expense"
        TRANSFER = "transfer", "Transfer"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="transactions",
    )
    kind = models.CharField(max_length=10, choices=Kind.choices)
    amount = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    date = models.DateField(default=timezone.localdate)
    category = models.ForeignKey(
        Category,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="transactions",
    )
    loan = models.ForeignKey(
        Loan,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="transfers",
    )
    goal = models.ForeignKey(
        Goal,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="transfers",
    )
    investment = models.ForeignKey(
        Investment,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="transfers",
    )
    description = models.CharField(max_length=200, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["user", "date"]),
        ]
        constraints = [
            models.CheckConstraint(
                name="transaction_kind_target_integrity",
                condition=(
                    (
                        Q(kind__in=["income", "expense"])
                        & Q(category__isnull=False)
                        & Q(loan__isnull=True)
                        & Q(goal__isnull=True)
                        & Q(investment__isnull=True)
                    )
                    | (
                        Q(kind="transfer")
                        & Q(category__isnull=True)
                        & (
                            (
                                Q(loan__isnull=False)
                                & Q(goal__isnull=True)
                                & Q(investment__isnull=True)
                            )
                            | (
                                Q(loan__isnull=True)
                                & Q(goal__isnull=False)
                                & Q(investment__isnull=True)
                            )
                            | (
                                Q(loan__isnull=True)
                                & Q(goal__isnull=True)
                                & Q(investment__isnull=False)
                            )
                        )
                    )
                ),
            ),
        ]
        ordering = ["-date", "-id"]

    def clean(self) -> None:
        targets = [bool(self.loan_id), bool(self.goal_id), bool(self.investment_id)]
        target_count = sum(targets)

        if self.kind == self.Kind.TRANSFER:
            if self.category_id is not None:
                raise ValidationError({"category": "Transfer transactions cannot have a category."})
            if target_count != 1:
                raise ValidationError(
                    "Transfer transactions must link to exactly one loan, goal, or investment."
                )
            if self.user_id:
                for rel in (self.loan, self.goal, self.investment):
                    if rel is not None and rel.user_id != self.user_id:
                        raise ValidationError(
                            "Linked transfer target must belong to the same user."
                        )
        else:
            if self.category_id is None:
                raise ValidationError(
                    {"category": "Income and expense transactions require a category."}
                )
            if target_count != 0:
                raise ValidationError(
                    "Income and expense transactions cannot link to a loan, goal, or investment."
                )
            if self.user_id and self.category_id:
                if self.category.user_id != self.user_id:
                    raise ValidationError({"category": "Category must belong to the same user."})
                if self.category.kind != self.kind:
                    raise ValidationError(
                        {"category": "Category kind must match transaction kind."}
                    )

    def __str__(self) -> str:
        return f"{self.date} {self.kind} {self.amount}"


class Budget(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="budgets",
    )
    category = models.ForeignKey(
        Category,
        on_delete=models.CASCADE,
        related_name="budgets",
    )
    month = models.DateField()
    limit_amount = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )

    class Meta:
        indexes = [
            models.Index(fields=["user", "month"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "category", "month"],
                name="unique_user_category_month_budget",
            ),
        ]
        ordering = ["-month", "category__name"]

    def clean(self) -> None:
        if self.month:
            self.month = self.month.replace(day=1)
        if self.category_id and self.category.kind != Category.Kind.EXPENSE:
            raise ValidationError({"category": "Budgets apply only to expense categories."})

    def save(self, *args, **kwargs) -> None:
        if self.month:
            self.month = self.month.replace(day=1)
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return f"{self.category.name} - {self.month:%Y-%m}"


class RecurringItem(models.Model):
    class Kind(models.TextChoices):
        INCOME = "income", "Income"
        EXPENSE = "expense", "Expense"

    class Frequency(models.TextChoices):
        MONTHLY = "monthly", "Monthly"
        QUARTERLY = "quarterly", "Quarterly"
        YEARLY = "yearly", "Yearly"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="recurring_items",
    )
    name = models.CharField(max_length=100)
    kind = models.CharField(max_length=10, choices=Kind.choices)
    amount = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    category = models.ForeignKey(
        Category,
        on_delete=models.PROTECT,
        related_name="recurring_items",
    )
    frequency = models.CharField(max_length=15, choices=Frequency.choices)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["kind", "name"]

    def __str__(self) -> str:
        return f"{self.name} ({self.frequency})"
