from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import FinancialProfile
from finance.models import Budget, Category, RecurringItem, Transaction
from finance.services import seed_default_categories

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
