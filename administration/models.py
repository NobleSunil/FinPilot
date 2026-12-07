from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from accounts.validators import (
    EMERGENCY_MONTHS_VALIDATORS,
    PCT_0_30_VALIDATORS,
    PCT_0_60_VALIDATORS,
    PCT_0_100_VALIDATORS,
    RETIREMENT_YEARS_VALIDATORS,
)


class AdminActionLog(models.Model):
    class Action(models.TextChoices):
        USER_ACTIVATED = "user_activated", "User Activated"
        USER_DEACTIVATED = "user_deactivated", "User Deactivated"
        USER_DELETED = "user_deleted", "User Deleted"
        STAFF_GRANTED = "staff_granted", "Admin Granted"
        STAFF_REVOKED = "staff_revoked", "Admin Revoked"
        DEFAULTS_UPDATED = "defaults_updated", "Defaults Updated"
        CATEGORY_ADDED = "category_added", "Category Added"
        CATEGORY_UPDATED = "category_updated", "Category Updated"
        CATEGORY_TOGGLED = "category_toggled", "Category Toggled"
        CATEGORY_DELETED = "category_deleted", "Category Deleted"
        FEEDBACK_UPDATED = "feedback_updated", "Feedback Updated"

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="admin_actions",
    )
    action = models.CharField(max_length=32, choices=Action.choices)
    target_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="admin_targeted_logs",
    )
    detail = models.CharField(max_length=200, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["-created_at"]),
        ]
        ordering = ["-created_at", "-id"]

    def __str__(self) -> str:
        actor_name = self.actor.username if self.actor else "system"
        return f"{actor_name}: {self.get_action_display()}"


class _SingletonQuerySet(models.QuerySet):
    def delete(self):
        raise ValidationError("SystemDefaults singleton cannot be deleted.")


class SystemDefaults(models.Model):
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
    emergency_months = models.PositiveSmallIntegerField(
        default=6,
        validators=EMERGENCY_MONTHS_VALIDATORS,
    )
    retirement_years = models.PositiveSmallIntegerField(
        default=25,
        validators=RETIREMENT_YEARS_VALIDATORS,
    )

    objects = _SingletonQuerySet.as_manager()

    class Meta:
        verbose_name = "System defaults"
        verbose_name_plural = "System defaults"

    @classmethod
    def get(cls) -> "SystemDefaults":
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj

    def save(self, *args, **kwargs) -> None:
        self.pk = 1
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("SystemDefaults singleton cannot be deleted.")

    def __str__(self) -> str:
        return "Platform System Defaults"


class DefaultCategory(models.Model):
    class Kind(models.TextChoices):
        INCOME = "income", "Income"
        EXPENSE = "expense", "Expense"

    name = models.CharField(max_length=100)
    kind = models.CharField(max_length=10, choices=Kind.choices)
    is_essential = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["name", "kind"],
                name="unique_default_category_name_kind",
            ),
        ]
        ordering = ["kind", "name"]
        verbose_name_plural = "default categories"

    def __str__(self) -> str:
        return f"{self.name} ({self.get_kind_display()})"


class UserFeedback(models.Model):
    class Category(models.TextChoices):
        GENERAL = "general", "General Feedback"
        BUG = "bug", "Bug Report"
        FEATURE = "feature", "Feature Request"
        IMPROVEMENT = "improvement", "Improvement Idea"

    class Status(models.TextChoices):
        NEW = "new", "New"
        REVIEWED = "reviewed", "Reviewed"
        RESOLVED = "resolved", "Resolved"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="feedbacks",
    )
    category = models.CharField(
        max_length=24,
        choices=Category.choices,
        default=Category.GENERAL,
    )
    subject = models.CharField(max_length=120)
    message = models.TextField(max_length=2000)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.NEW,
    )
    admin_note = models.CharField(max_length=500, blank=True, default="")
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviewed_feedbacks",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=["status", "-created_at"]),
        ]
        ordering = ["-created_at", "-id"]

    def __str__(self) -> str:
        return f"{self.user.username}: {self.subject}"
