from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import FinancialProfile
from finance.models import Budget, Category, Goal, Investment, Loan, RecurringItem, Transaction
from finance.services import (
    avg_monthly_essential,
    avg_monthly_surplus,
    get_dashboard_summary,
    goal_status,
    investment_status,
    loan_status,
    seed_default_categories,
)

User = get_user_model()


def _create_onboarded_user(username: str, email: str) -> User:
    user = User.objects.create_user(username=username, email=email, password="Password123!")
    FinancialProfile.objects.create(user=user, onboarding_completed=True)
    seed_default_categories(user)
    return user


class DataIsolationAndFeatureTests(TestCase):
    def setUp(self):
        self.user_a = _create_onboarded_user("user_a", "a@example.com")
        self.user_b = _create_onboarded_user("user_b", "b@example.com")

        self.cat_a_exp = Category.objects.get(
            user=self.user_a,
            name="Food & Groceries",
            kind=Category.Kind.EXPENSE,
        )
        self.cat_b_exp = Category.objects.get(
            user=self.user_b,
            name="Food & Groceries",
            kind=Category.Kind.EXPENSE,
        )
        self.tx_a = Transaction.objects.create(
            user=self.user_a,
            kind=Transaction.Kind.EXPENSE,
            amount=Decimal("1250.00"),
            date=timezone.localdate(),
            category=self.cat_a_exp,
            description="User A groceries",
        )
        self.budget_a = Budget.objects.create(
            user=self.user_a,
            category=self.cat_a_exp,
            month=timezone.localdate().replace(day=1),
            limit_amount=Decimal("5000.00"),
        )
        self.recurring_a = RecurringItem.objects.create(
            user=self.user_a,
            name="User A Gym",
            kind=RecurringItem.Kind.EXPENSE,
            amount=Decimal("1500.00"),
            category=self.cat_a_exp,
            frequency=RecurringItem.Frequency.MONTHLY,
        )

    def test_user_b_gets_404_on_user_a_objects(self):
        self.client.force_login(self.user_b)

        get_urls = [
            reverse("transaction_edit", args=[self.tx_a.pk]),
            reverse("budget_edit", args=[self.budget_a.pk]),
            reverse("recurring_edit", args=[self.recurring_a.pk]),
            reverse("category_edit", args=[self.cat_a_exp.pk]),
        ]
        for url in get_urls:
            self.assertEqual(self.client.get(url).status_code, 404, f"Expected 404 on GET {url}")

        post_urls = [
            reverse("transaction_edit", args=[self.tx_a.pk]),
            reverse("transaction_delete", args=[self.tx_a.pk]),
            reverse("budget_edit", args=[self.budget_a.pk]),
            reverse("budget_delete", args=[self.budget_a.pk]),
            reverse("recurring_edit", args=[self.recurring_a.pk]),
            reverse("recurring_delete", args=[self.recurring_a.pk]),
            reverse("recurring_toggle", args=[self.recurring_a.pk]),
            reverse("category_edit", args=[self.cat_a_exp.pk]),
            reverse("category_delete", args=[self.cat_a_exp.pk]),
        ]
        for url in post_urls:
            self.assertEqual(self.client.post(url).status_code, 404, f"Expected 404 on POST {url}")

    def test_user_b_cannot_post_transaction_with_user_a_category(self):
        self.client.force_login(self.user_b)
        response = self.client.post(
            reverse("transaction_create"),
            {
                "kind": Transaction.Kind.EXPENSE,
                "amount": "500.00",
                "date": timezone.localdate().isoformat(),
                "category": self.cat_a_exp.pk,
                "description": "Cross-tenant attempt",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Transaction.objects.filter(user=self.user_b).exists())

    def test_budget_utilisation_displayed_correctly(self):
        today = timezone.localdate()
        Transaction.objects.create(
            user=self.user_a,
            kind=Transaction.Kind.EXPENSE,
            amount=Decimal("2750.00"),
            date=today,
            category=self.cat_a_exp,
            description="More groceries",
        )
        # Total spent on Food & Groceries = 1250 + 2750 = 4000 / 5000 limit = 80.00%
        self.client.force_login(self.user_a)
        resp = self.client.get(f"{reverse('budget_list')}?month={today:%Y-%m}")
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "80.00%")
        self.assertContains(resp, "₹4,000.00")
        self.assertContains(resp, "₹5,000.00")

    def test_htmx_transaction_filter_partial(self):
        self.client.force_login(self.user_a)
        resp = self.client.get(
            reverse("transaction_list"),
            {"q": "groceries"},
            HTTP_HX_REQUEST="true",
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "User A groceries")
        self.assertNotContains(resp, "<aside")

    def test_category_delete_protected_shows_friendly_message(self):
        self.client.force_login(self.user_a)
        resp = self.client.post(
            reverse("category_delete", args=[self.cat_a_exp.pk]),
            follow=True,
        )
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(Category.objects.filter(pk=self.cat_a_exp.pk).exists())
        self.assertContains(resp, "Cannot delete this category")

    def test_budget_month_normalized_to_first_day(self):
        budget = Budget.objects.create(
            user=self.user_b,
            category=self.cat_b_exp,
            month=date(2026, 11, 18),
            limit_amount=Decimal("3000.00"),
        )
        self.assertEqual(budget.month, date(2026, 11, 1))


class Phase2AServiceTests(TestCase):
    def setUp(self):
        self.user = _create_onboarded_user("svc_user", "svc@example.com")
        self.user.profile.opening_balance = Decimal("50000.00")
        self.user.profile.save(update_fields=["opening_balance"])

    def test_goal_contribution_preserves_net_worth(self):
        goal = Goal.objects.create(
            user=self.user,
            name="Laptop",
            target_amount=Decimal("80000.00"),
            initial_saved=Decimal("5000.00"),
        )
        before = get_dashboard_summary(self.user)
        self.assertEqual(before["cash_balance"], Decimal("50000.00"))
        self.assertEqual(before["total_goal_saved"], Decimal("5000.00"))
        self.assertEqual(before["net_worth"], Decimal("55000.00"))

        Transaction.objects.create(
            user=self.user,
            kind=Transaction.Kind.TRANSFER,
            amount=Decimal("10000.00"),
            date=timezone.localdate(),
            goal=goal,
            description="Goal deposit",
        )
        after = get_dashboard_summary(self.user)
        self.assertEqual(after["cash_balance"], Decimal("40000.00"))
        self.assertEqual(after["total_goal_saved"], Decimal("15000.00"))
        self.assertEqual(after["net_worth"], before["net_worth"])

    def test_loan_repayment_changes_net_worth_only_by_interest(self):
        loan = Loan.objects.create(
            user=self.user,
            name="Car Loan",
            original_amount=Decimal("120000.00"),
            annual_rate=Decimal("12.00"),
            tenure_months=12,
        )
        before = get_dashboard_summary(self.user)
        # Cash 50000 - Debt 120000 = -70000
        self.assertEqual(before["net_worth"], Decimal("-70000.00"))

        Transaction.objects.create(
            user=self.user,
            kind=Transaction.Kind.TRANSFER,
            amount=Decimal("10000.00"),
            date=timezone.localdate(),
            loan=loan,
            description="EMI 1",
        )
        # 1 month interest at 12% on 120000 = 1200.00; principal = 8800.00; outstanding = 111200.00
        st = loan_status(loan)
        self.assertEqual(st["interest_paid"], Decimal("1200.00"))
        self.assertEqual(st["principal_paid"], Decimal("8800.00"))
        self.assertEqual(st["outstanding"], Decimal("111200.00"))

        after = get_dashboard_summary(self.user)
        self.assertEqual(after["cash_balance"], Decimal("40000.00"))
        self.assertEqual(after["total_debt_outstanding"], Decimal("111200.00"))
        self.assertEqual(before["net_worth"] - after["net_worth"], Decimal("1200.00"))

    def test_investment_goal_essential_and_surplus_services(self):
        inv = Investment.objects.create(
            user=self.user,
            name="Nifty Index",
            category=Investment.CategoryChoice.INDEX,
            initial_invested=Decimal("20000.00"),
            current_value=Decimal("25000.00"),
        )
        Transaction.objects.create(
            user=self.user,
            kind=Transaction.Kind.TRANSFER,
            amount=Decimal("5000.00"),
            date=timezone.localdate(),
            investment=inv,
        )
        ist = investment_status(inv)
        self.assertEqual(ist["invested"], Decimal("25000.00"))
        self.assertEqual(ist["value"], Decimal("25000.00"))
        self.assertEqual(ist["gain_loss_pct"], Decimal("0.00"))

        # Fallback avg_monthly_essential from active essential recurring items
        rent_cat = Category.objects.get(
            user=self.user, name="Rent & Housing", kind=Category.Kind.EXPENSE
        )
        RecurringItem.objects.create(
            user=self.user,
            name="Rent",
            kind=RecurringItem.Kind.EXPENSE,
            amount=Decimal("18000.00"),
            category=rent_cat,
            frequency=RecurringItem.Frequency.MONTHLY,
        )
        self.assertEqual(avg_monthly_essential(self.user), Decimal("18000.00"))

        # With actual essential transactions + income, avg_monthly_essential and surplus update
        salary_cat = Category.objects.get(
            user=self.user, name="Salary", kind=Category.Kind.INCOME
        )
        today = timezone.localdate()
        Transaction.objects.create(
            user=self.user,
            kind=Transaction.Kind.INCOME,
            amount=Decimal("60000.00"),
            date=today,
            category=salary_cat,
        )
        Transaction.objects.create(
            user=self.user,
            kind=Transaction.Kind.EXPENSE,
            amount=Decimal("22000.00"),
            date=today,
            category=rent_cat,
        )
        self.assertEqual(avg_monthly_essential(self.user), Decimal("22000.00"))
        self.assertEqual(avg_monthly_surplus(self.user), Decimal("38000.00"))

        goal = Goal.objects.create(
            user=self.user,
            name="Bike",
            target_amount=Decimal("100000.00"),
            target_date=date(today.year + 1, today.month, 1),
        )
        gst = goal_status(goal, today=today)
        self.assertEqual(gst["required_monthly"], Decimal("8333.33"))
