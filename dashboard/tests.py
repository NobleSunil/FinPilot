from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import FinancialProfile
from finance.models import Category, Goal, Transaction
from finance.services import seed_default_categories

User = get_user_model()


class DashboardTests(TestCase):
    def test_dashboard_metrics_and_transfer_exclusion(self):
        user = User.objects.create_user(
            username="dash_user",
            email="dash@example.com",
            password="Password123!",
        )
        FinancialProfile.objects.create(
            user=user,
            opening_balance=Decimal("10000.00"),
            onboarding_completed=True,
        )
        seed_default_categories(user)
        salary_cat = Category.objects.get(user=user, name="Salary", kind=Category.Kind.INCOME)
        rent_cat = Category.objects.get(
            user=user,
            name="Rent & Housing",
            kind=Category.Kind.EXPENSE,
        )
        goal = Goal.objects.create(
            user=user,
            name="Emergency Fund",
            goal_type=Goal.GoalType.EMERGENCY,
            target_amount=Decimal("100000.00"),
        )
        today = timezone.localdate()

        Transaction.objects.create(
            user=user,
            kind=Transaction.Kind.INCOME,
            amount=Decimal("50000.00"),
            date=today,
            category=salary_cat,
            description="Salary",
        )
        Transaction.objects.create(
            user=user,
            kind=Transaction.Kind.EXPENSE,
            amount=Decimal("30000.00"),
            date=today,
            category=rent_cat,
            description="Rent",
        )
        # Transfer to goal reduces cash balance in Phase 2A, not expenses/savings rate
        Transaction.objects.create(
            user=user,
            kind=Transaction.Kind.TRANSFER,
            amount=Decimal("5000.00"),
            date=today,
            goal=goal,
            description="Goal contribution",
        )

        self.client.force_login(user)
        response = self.client.get(reverse("dashboard"))
        self.assertEqual(response.status_code, 200)
        summary = response.context["summary"]
        self.assertEqual(summary["income"], Decimal("50000.00"))
        self.assertEqual(summary["expense"], Decimal("30000.00"))
        self.assertEqual(summary["surplus"], Decimal("20000.00"))
        self.assertEqual(summary["savings_rate"], Decimal("40.00"))
        self.assertEqual(summary["essential_spending"], Decimal("30000.00"))
        self.assertContains(response, "40.00%")
        self.assertContains(response, "₹20,000.00")
