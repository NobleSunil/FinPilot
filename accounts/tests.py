import re
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.test import Client, RequestFactory, SimpleTestCase, TestCase, override_settings
from django.urls import URLPattern, URLResolver, get_resolver, reverse
from django.views.defaults import page_not_found, permission_denied, server_error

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


class SettingsAssumptionsTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="assume_user", email="assume@example.com", password="Password123!"
        )
        FinancialProfile.objects.create(user=self.user, onboarding_completed=True)
        self.client.login(username="assume_user", password="Password123!")

    def test_settings_assumptions_validation_and_persistence(self):
        bad_wants = self.client.post(
            reverse("settings"),
            {
                "first_name": "Assume",
                "email": "assume@example.com",
                "emergency_months": "6",
                "opening_balance": "10000.00",
                "risk_level": "moderate",
                "high_interest_threshold_pct": "12.00",
                "wants_pct": "65.00",
                "debt_share_pct": "60.00",
                "inflation_pct": "6.00",
                "salary_growth_pct": "6.00",
                "expense_growth_pct": "6.00",
                "expected_return_pct": "10.00",
                "post_retirement_return_pct": "7.00",
                "current_age": "26",
                "retirement_age": "58",
                "retirement_years": "25",
            },
        )
        self.assertEqual(bad_wants.status_code, 200)
        self.assertContains(bad_wants, "Ensure this value is less than or equal to 60.")

        bad_ages = self.client.post(
            reverse("settings"),
            {
                "first_name": "Assume",
                "email": "assume@example.com",
                "emergency_months": "6",
                "opening_balance": "10000.00",
                "risk_level": "moderate",
                "high_interest_threshold_pct": "12.00",
                "wants_pct": "20.00",
                "debt_share_pct": "60.00",
                "inflation_pct": "6.00",
                "salary_growth_pct": "6.00",
                "expense_growth_pct": "6.00",
                "expected_return_pct": "10.00",
                "post_retirement_return_pct": "7.00",
                "current_age": "55",
                "retirement_age": "50",
                "retirement_years": "25",
            },
        )
        self.assertEqual(bad_ages.status_code, 200)
        self.assertContains(bad_ages, "Retirement age must be greater than current age.")

        ok = self.client.post(
            reverse("settings"),
            {
                "first_name": "Assume",
                "email": "assume@example.com",
                "emergency_months": "6",
                "opening_balance": "10000.00",
                "risk_level": "aggressive",
                "high_interest_threshold_pct": "11.50",
                "wants_pct": "25.00",
                "debt_share_pct": "50.00",
                "inflation_pct": "6.50",
                "salary_growth_pct": "7.00",
                "expense_growth_pct": "5.50",
                "expected_return_pct": "11.00",
                "post_retirement_return_pct": "7.50",
                "current_age": "27",
                "retirement_age": "60",
                "retirement_years": "25",
            },
        )
        self.assertRedirects(ok, reverse("settings"))
        profile = FinancialProfile.objects.get(user=self.user)
        self.assertEqual(profile.wants_pct, Decimal("25.00"))
        self.assertEqual(profile.current_age, 27)
        self.assertEqual(profile.retirement_age, 60)


def _iter_named_urls(patterns, namespace=None):
    for entry in patterns:
        if isinstance(entry, URLResolver):
            ns = entry.namespace or namespace
            yield from _iter_named_urls(entry.url_patterns, ns)
        elif isinstance(entry, URLPattern) and entry.name:
            full_name = f"{namespace}:{entry.name}" if namespace else entry.name
            yield full_name, str(entry.pattern)


class SecurityHardeningTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user(
            username="sec_user", email="sec@example.com", password="StrongPassword123!"
        )
        FinancialProfile.objects.create(user=self.user, onboarding_completed=True)

    def tearDown(self):
        cache.clear()

    def test_every_authenticated_url_redirects_anonymous_to_login(self):
        public_allowlist = {
            "landing",
            "login",
            "register",
            "logout",
            "password_reset",
            "password_reset_done",
            "password_reset_confirm",
            "password_reset_complete",
            "healthz",
        }
        tested = 0
        for name, raw_pattern in _iter_named_urls(get_resolver().url_patterns):
            if name in public_allowlist or name.startswith("admin:"):
                continue
            kwargs = {"pk": 1} if "<int:pk>" in raw_pattern else {}
            url = reverse(name, kwargs=kwargs)
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 302, f"Expected redirect on {name} ({url})")
            self.assertIn(reverse("login"), resp.url)
            tested += 1
        self.assertGreaterEqual(tested, 30)

    def test_csrf_enforced_and_security_headers_present(self):
        csrf_client = Client(enforce_csrf_checks=True)
        resp_login = csrf_client.post(
            reverse("login"), {"username": "sec_user", "password": "StrongPassword123!"}
        )
        self.assertEqual(resp_login.status_code, 403)

        resp_tx = self.client.get(reverse("landing"))
        self.assertEqual(resp_tx.headers.get("X-Frame-Options"), "DENY")
        self.assertEqual(resp_tx.headers.get("X-Content-Type-Options"), "nosniff")
        self.assertEqual(resp_tx.headers.get("Referrer-Policy"), "same-origin")

    def test_healthz_ok_and_db_failure_returns_503(self):
        ok = self.client.get(reverse("healthz"))
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(ok.json(), {"status": "ok"})

        with patch("config.urls.connection.cursor", side_effect=RuntimeError("DB down")):
            fail = self.client.get(reverse("healthz"))
        self.assertEqual(fail.status_code, 503)
        self.assertEqual(fail.json(), {"status": "unavailable"})

    def test_login_throttle_blocks_sixth_attempt_and_resets_on_success(self):
        for _ in range(5):
            resp = self.client.post(
                reverse("login"), {"username": "sec_user", "password": "WrongPassword!"}
            )
            self.assertEqual(resp.status_code, 200)
            self.assertNotContains(resp, "Too many failed login attempts.")

        blocked = self.client.post(
            reverse("login"), {"username": "sec_user", "password": "StrongPassword123!"}
        )
        self.assertEqual(blocked.status_code, 200)
        self.assertContains(blocked, "Too many failed login attempts.")

        cache.clear()
        ok = self.client.post(
            reverse("login"), {"username": "sec_user", "password": "StrongPassword123!"}
        )
        self.assertRedirects(ok, reverse("dashboard"))

        self.client.logout()
        wrong_after_reset = self.client.post(
            reverse("login"), {"username": "sec_user", "password": "WrongPassword!"}
        )
        self.assertEqual(wrong_after_reset.status_code, 200)
        self.assertNotContains(wrong_after_reset, "Too many failed login attempts.")


class UiAccessibilityAndErrorPagesTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="a11y_u", email="a11y@example.com", password="StrongPassword123!"
        )
        FinancialProfile.objects.create(user=self.user, onboarding_completed=True)
        self.client.login(username="a11y_u", password="StrongPassword123!")

    def test_accessibility_landmarks_and_error_describedby(self):
        resp = self.client.get(reverse("dashboard"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, '<html lang="en-IN">')
        self.assertContains(resp, 'href="#main-content"')
        self.assertContains(resp, 'aria-current="page"')
        self.assertContains(resp, 'hx-indicator="#fp-htmx-indicator"')

        bad = self.client.post(
            reverse("settings"),
            {
                "first_name": "A",
                "email": "not-an-email",
                "emergency_months": "6",
                "opening_balance": "0",
                "risk_level": "moderate",
                "high_interest_threshold_pct": "12",
                "wants_pct": "20",
                "debt_share_pct": "60",
                "inflation_pct": "6",
                "salary_growth_pct": "6",
                "expense_growth_pct": "6",
                "expected_return_pct": "10",
                "post_retirement_return_pct": "7",
                "retirement_years": "25",
            },
        )
        self.assertEqual(bad.status_code, 200)
        self.assertContains(bad, 'aria-describedby="id_email-error"')
        self.assertContains(bad, 'aria-invalid="true"')
        self.assertContains(bad, 'id="id_email-error"')

    @override_settings(DEBUG=False, ALLOWED_HOSTS=["testserver", "localhost"])
    def test_custom_403_404_500_templates(self):
        resp_404 = self.client.get("/does-not-exist-anywhere/")
        self.assertEqual(resp_404.status_code, 404)
        self.assertContains(resp_404, "We couldn't find that page", status_code=404)

        rf = RequestFactory()
        req = rf.get("/")
        req.user = self.user
        res_403 = permission_denied(req, Exception("denied"))
        self.assertEqual(res_403.status_code, 403)
        self.assertIn(b"403", res_403.content)

        res_404 = page_not_found(req, Exception("missing"))
        self.assertEqual(res_404.status_code, 404)

        res_500 = server_error(rf.get("/"))
        self.assertEqual(res_500.status_code, 500)
        self.assertIn(b"500", res_500.content)
        self.assertIn(b"Something went wrong", res_500.content)
