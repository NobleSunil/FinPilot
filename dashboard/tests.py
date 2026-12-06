from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import FinancialProfile
from finance.models import Category, Goal, Investment, Loan, Transaction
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

    def test_dashboard_net_worth_and_interest_in_savings_rate(self):
        user = User.objects.create_user(
            username="nw_user",
            email="nw@example.com",
            password="Password123!",
        )
        FinancialProfile.objects.create(
            user=user,
            opening_balance=Decimal("100000.00"),
            onboarding_completed=True,
        )
        seed_default_categories(user)
        salary_cat = Category.objects.get(user=user, name="Salary", kind=Category.Kind.INCOME)
        rent_cat = Category.objects.get(
            user=user, name="Rent & Housing", kind=Category.Kind.EXPENSE
        )
        loan = Loan.objects.create(
            user=user,
            name="Personal Loan",
            original_amount=Decimal("120000.00"),
            annual_rate=Decimal("12.00"),
            tenure_months=12,
        )
        goal = Goal.objects.create(
            user=user,
            name="Emergency Fund",
            goal_type=Goal.GoalType.EMERGENCY,
            target_amount=Decimal("150000.00"),
            initial_saved=Decimal("20000.00"),
        )
        inv = Investment.objects.create(
            user=user,
            name="Index Fund",
            category=Investment.CategoryChoice.INDEX,
            initial_invested=Decimal("30000.00"),
            current_value=Decimal("35000.00"),
        )
        today = timezone.localdate()

        # Income 50,000; Expense 20,000
        Transaction.objects.create(
            user=user, kind=Transaction.Kind.INCOME, amount=Decimal("50000.00"),
            date=today, category=salary_cat,
        )
        Transaction.objects.create(
            user=user, kind=Transaction.Kind.EXPENSE, amount=Decimal("20000.00"),
            date=today, category=rent_cat,
        )
        # Loan repayment 10,000 -> interest = 1,200, principal = 8,800 -> outstanding = 111,200
        Transaction.objects.create(
            user=user, kind=Transaction.Kind.TRANSFER, amount=Decimal("10000.00"),
            date=today, loan=loan,
        )
        # Goal contribution 5,000 -> goal saved = 25,000
        Transaction.objects.create(
            user=user, kind=Transaction.Kind.TRANSFER, amount=Decimal("5000.00"),
            date=today, goal=goal,
        )
        # Investment contribution 5,000 -> investment value stays manual 35,000 (or invested 35,000)
        Transaction.objects.create(
            user=user, kind=Transaction.Kind.TRANSFER, amount=Decimal("5000.00"),
            date=today, investment=inv,
        )

        # cash = 100000 + 50000 - 20000 - (10000 + 5000 + 5000) = 110,000
        # spending = 20000 + 1200 = 21200; surplus = 28800; savings_rate = 57.60%
        # net_worth = 110000 + 25000 + 35000 - 111200 = 58,800
        self.client.force_login(user)
        resp = self.client.get(reverse("dashboard"))
        self.assertEqual(resp.status_code, 200)
        summary = resp.context["summary"]
        self.assertEqual(summary["cash_balance"], Decimal("110000.00"))
        self.assertEqual(summary["loan_interest_paid"], Decimal("1200.00"))
        self.assertEqual(summary["surplus"], Decimal("28800.00"))
        self.assertEqual(summary["savings_rate"], Decimal("57.60"))
        self.assertEqual(summary["total_goal_saved"], Decimal("25000.00"))
        self.assertEqual(summary["total_investment_value"], Decimal("35000.00"))
        self.assertEqual(summary["total_debt_outstanding"], Decimal("111200.00"))
        self.assertEqual(summary["net_worth"], Decimal("58800.00"))
