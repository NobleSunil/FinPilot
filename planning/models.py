from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models


class AllocationPlan(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="allocation_plans",
    )
    month = models.DateField()
    income = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    is_deficit = models.BooleanField(default=False)
    lines = models.JSONField(default=list)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "month"],
                name="unique_user_month_allocation_plan",
            ),
        ]
        ordering = ["-month", "-created_at"]

    def save(self, *args, **kwargs) -> None:
        if self.month:
            self.month = self.month.replace(day=1)
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return f"{self.user.username} allocation {self.month:%Y-%m}"
