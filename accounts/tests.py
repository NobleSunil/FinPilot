import re
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from accounts.models import FinancialProfile
from accounts.templatetags.currency_tags import format_inr
from finance.models import Category, RecurringItem

User = get_user_model()


class InrFilterTests(SimpleTestCase):
    def test_indian_grouping(self):
        self.assertEqual(format_inr(Decimal("1234567.5")), "₹12,34,567.50")
        self.assertEqual(format_inr(123456), "₹1,23,456.00")
        self.assertEqual(format_inr(12345), "₹12,345.00")
        self.assertEqual(format_inr(1000), "₹1,000.00")
        self.assertEqual(format_inr(999), "₹999.00")
        self.assertEqual(format_inr(0), "₹0.00")

    def test_negative_and_rounding(self):
        self.assertEqual(format_inr(Decimal("-1234567.5")), "-₹12,34,567.50")
        self.assertEqual(format_inr(Decimal("10.005")), "₹10.01")

    def test_empty_values(self):
        self.assertEqual(format_inr(None), "")
        self.assertEqual(format_inr(""), "")


class AuthAndOnboardingTests(TestCase):
    def test_registration_creates_profile_and_default_categories(self):
        response = self.client.post(
            reverse("register"),
            {
                "username": "alice",
                "email": "alice@example.com",
                "password1": "StrongPass123!",
                "password2": "StrongPass123!",
            },
        )
        self.assertRedirects(response, reverse("onboarding"))
        user = User.objects.get(username="alice")
        self.assertTrue(hasattr(user, "profile"))
        self.assertFalse(user.profile.onboarding_completed)
        self.assertEqual(Category.objects.filter(user=user).count(), 13)
        self.assertTrue(Category.objects.filter(user=user, name="Salary", kind="income").exists())

    def test_onboarding_gate_and_completion_with_salary(self):
        user = User.objects.create_user(
            username="bob",
            email="bob@example.com",
            password="Password123!",
        )
        FinancialProfile.objects.create(user=user, onboarding_completed=False)
        self.client.force_login(user)

        gated = self.client.get(reverse("dashboard"))
        self.assertRedirects(gated, reverse("onboarding"))

        res = self.client.post(
            reverse("onboarding"),
            {
                "opening_balance": "15000.00",
                "risk_level": FinancialProfile.RiskLevel.MODERATE,
                "monthly_salary": "75000.00",
            },
        )
        self.assertRedirects(res, reverse("dashboard"))
        user.profile.refresh_from_db()
        self.assertTrue(user.profile.onboarding_completed)
        self.assertEqual(user.profile.opening_balance, Decimal("15000.00"))
        self.assertTrue(
            RecurringItem.objects.filter(
                user=user,
                name="Salary",
                kind="income",
                amount=Decimal("75000.00"),
                frequency="monthly",
            ).exists()
        )

    def test_login_required_on_all_app_pages(self):
        protected_urls = [
            reverse("dashboard"),
            reverse("settings"),
            reverse("password_change"),
            reverse("onboarding"),
            reverse("transaction_list"),
            reverse("transaction_create"),
            reverse("budget_list"),
            reverse("budget_create"),
            reverse("recurring_list"),
            reverse("recurring_create"),
            reverse("category_list"),
            reverse("category_create"),
        ]
        for url in protected_urls:
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 302, f"Expected redirect for {url}")
            self.assertIn(reverse("login"), resp["Location"])

    def test_password_reset_flow(self):
        user = User.objects.create_user(
            username="resetter",
            email="resetter@example.com",
            password="OldPassword123!",
        )
        login_page = self.client.get(reverse("login"))
        self.assertContains(login_page, reverse("password_reset"))

        reset_page = self.client.get(reverse("password_reset"))
        self.assertEqual(reset_page.status_code, 200)

        post_resp = self.client.post(
            reverse("password_reset"),
            {"email": "resetter@example.com"},
        )
        self.assertRedirects(post_resp, reverse("password_reset_done"))
        self.assertEqual(len(mail.outbox), 1)

        match = re.search(r"https?://[^/]+(/reset/[^\s]+)", mail.outbox[0].body)
        self.assertIsNotNone(match)
        confirm_url = match.group(1)

        confirm_get = self.client.get(confirm_url, follow=True)
        self.assertEqual(confirm_get.status_code, 200)
        token_url = confirm_get.request["PATH_INFO"]

        confirm_post = self.client.post(
            token_url,
            {"new_password1": "NewStrongPass456!", "new_password2": "NewStrongPass456!"},
        )
        self.assertRedirects(confirm_post, reverse("password_reset_complete"))

        user.refresh_from_db()
        self.assertTrue(user.check_password("NewStrongPass456!"))

    def test_case_insensitive_username_and_email_login_and_eye_toggle(self):
        user = User.objects.create_user(
            username="CaseUser",
            email="caseuser@example.com",
            password="Password123!",
        )
        FinancialProfile.objects.create(user=user, onboarding_completed=True)

        login_get = self.client.get(reverse("login"))
        self.assertContains(login_get, "data-toggle-password")
        self.assertContains(login_get, "Username or Email")

        # Case-insensitive username login
        resp_user = self.client.post(
            reverse("login"),
            {"username": "caseuser", "password": "Password123!"},
        )
        self.assertRedirects(resp_user, reverse("dashboard"))
        self.client.logout()

        # Email login
        resp_email = self.client.post(
            reverse("login"),
            {"username": "CaseUser@Example.com", "password": "Password123!"},
        )
        self.assertRedirects(resp_email, reverse("dashboard"))

        # Case-insensitive username uniqueness on registration
        dup_reg = self.client.post(
            reverse("register"),
            {
                "username": "caseuser",
                "email": "other@example.com",
                "password1": "StrongPass123!",
                "password2": "StrongPass123!",
            },
        )
        self.assertEqual(dup_reg.status_code, 200)
        self.assertContains(dup_reg, "This username is already taken.")
