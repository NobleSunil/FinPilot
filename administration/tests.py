import io
import os
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.management import CommandError, call_command
from django.db import connection
from django.test import Client, TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from accounts.models import FinancialProfile
from administration.models import AdminActionLog, DefaultCategory, SystemDefaults, UserFeedback
from administration.services import (
    add_default_category,
    delete_default_category,
    delete_user,
    platform_stats,
    set_staff,
    set_user_active,
    toggle_default_category,
    update_default_category,
    update_defaults,
)
from administration.urls import urlpatterns as admin_panel_urlpatterns
from finance.models import (
    Budget,
    Category,
    Goal,
    Investment,
    Loan,
    RecurringItem,
    Transaction,
)
from finance.services import seed_default_categories
from planning.models import AllocationPlan

User = get_user_model()


class AdministrationServiceTests(TestCase):
    def setUp(self):
        self.superuser = User.objects.create_superuser(
            username="adm_super", email="super@example.com", password="StrongPassword123!"
        )
        self.staff = User.objects.create_user(
            username="adm_staff",
            email="staff@example.com",
            password="StrongPassword123!",
            is_staff=True,
        )
        self.normal = User.objects.create_user(
            username="adm_user", email="user@example.com", password="StrongPassword123!"
        )
        FinancialProfile.objects.create(user=self.normal, onboarding_completed=True)
        seed_default_categories(self.normal)

    def test_platform_stats_aggregate_counts_and_six_month_series(self):
        today = timezone.localdate()
        sal = Category.objects.get(user=self.normal, name="Salary", kind="income")
        Transaction.objects.create(
            user=self.normal,
            kind=Transaction.Kind.INCOME,
            category=sal,
            amount=Decimal("98765.43"),
            date=today,
            description="PRIVATE_SALARY_DESC",
        )
        Loan.objects.create(
            user=self.normal,
            name="Private Loan",
            original_amount=Decimal("100000.00"),
            annual_rate=Decimal("10.00"),
            tenure_months=12,
            emi_amount=Decimal("8792.00"),
        )
        Goal.objects.create(
            user=self.normal,
            name="Private Goal",
            target_amount=Decimal("50000.00"),
        )
        old_user = User.objects.create_user(
            username="old_inactive",
            email="old@example.com",
            password="StrongPassword123!",
            is_active=False,
        )
        User.objects.filter(pk=old_user.pk).update(
            date_joined=timezone.now() - timedelta(days=45)
        )

        stats = platform_stats()
        self.assertEqual(stats["total_users"], 4)
        self.assertEqual(stats["active_users"], 3)
        self.assertEqual(stats["inactive_users"], 1)
        self.assertEqual(stats["staff_count"], 2)
        self.assertEqual(stats["onboarded_users"], 1)
        self.assertEqual(stats["transactions_count"], 1)
        self.assertEqual(stats["loans_count"], 1)
        self.assertEqual(stats["goals_count"], 1)
        self.assertEqual(stats["investments_count"], 0)
        self.assertEqual(len(stats["signups_6m"]["labels"]), 6)
        self.assertEqual(len(stats["signups_6m"]["values"]), 6)
        self.assertNotIn("PRIVATE_SALARY_DESC", str(stats))
        self.assertNotIn("98765", str(stats))

    def test_user_status_and_staff_rules_and_audit_logging(self):
        other_super = User.objects.create_superuser(
            username="adm_super2", email="super2@example.com", password="StrongPassword123!"
        )
        set_user_active(self.superuser, other_super, False)
        other_super.refresh_from_db()
        self.assertFalse(other_super.is_active)
        self.assertEqual(AdminActionLog.objects.count(), 1)
        with self.assertRaises(ValidationError):
            set_user_active(self.superuser, self.superuser, False)
        with self.assertRaises(ValidationError):
            set_user_active(self.staff, self.superuser, False)
        other_staff = User.objects.create_user(
            username="adm_staff2", email="s2@example.com", password="Password123!", is_staff=True
        )
        with self.assertRaises(ValidationError):
            set_user_active(self.staff, other_staff, False)
        with self.assertRaises(ValidationError):
            set_staff(self.staff, self.normal, True)
        with self.assertRaises(ValidationError):
            set_staff(self.superuser, self.superuser, False)
        self.assertEqual(AdminActionLog.objects.count(), 1)

        set_user_active(self.staff, self.normal, False)
        self.normal.refresh_from_db()
        self.assertFalse(self.normal.is_active)
        self.assertEqual(AdminActionLog.objects.count(), 2)
        log = AdminActionLog.objects.first()
        self.assertEqual(log.action, AdminActionLog.Action.USER_DEACTIVATED)
        self.assertEqual(log.actor, self.staff)
        self.assertEqual(log.target_user, self.normal)

        set_staff(self.superuser, self.normal, True)
        self.normal.refresh_from_db()
        self.assertTrue(self.normal.is_staff)
        self.assertEqual(AdminActionLog.objects.count(), 3)

    def test_defaults_and_category_services(self):
        defaults = SystemDefaults.get()
        self.assertEqual(defaults.pk, 1)
        with self.assertRaises(ValidationError):
            defaults.delete()
        with self.assertRaises(ValidationError):
            SystemDefaults.objects.all().delete()

        updated = update_defaults(
            self.staff, {"inflation_pct": Decimal("7.50"), "emergency_months": 9}
        )
        self.assertEqual(updated.inflation_pct, Decimal("7.50"))
        self.assertEqual(updated.emergency_months, 9)

        cat = add_default_category(
            self.staff, name="Crypto", kind=DefaultCategory.Kind.EXPENSE, is_essential=False
        )
        update_default_category(
            self.staff, cat, name="Pet Care", kind=DefaultCategory.Kind.EXPENSE, is_essential=True
        )
        toggle_default_category(self.staff, cat)
        cat.refresh_from_db()
        self.assertFalse(cat.is_active)
        delete_default_category(self.staff, cat)
        self.assertEqual(AdminActionLog.objects.count(), 5)


class AdminPanelSecurityPrivacyTests(TestCase):
    def setUp(self):
        self.superuser = User.objects.create_superuser(
            username="p3_super", email="p3super@example.com", password="StrongPassword123!"
        )
        self.staff = User.objects.create_user(
            username="p3_staff",
            email="p3staff@example.com",
            password="StrongPassword123!",
            is_staff=True,
        )
        self.normal = User.objects.create_user(
            username="p3_user", email="p3user@example.com", password="StrongPassword123!"
        )
        FinancialProfile.objects.create(user=self.normal, onboarding_completed=True)
        seed_default_categories(self.normal)

    def test_programmatic_access_control_on_all_staff_urls(self):
        action_names = {
            "user_toggle_active",
            "user_toggle_staff",
            "user_delete",
            "category_toggle",
            "category_delete",
            "feedback_update",
        }
        default_cat = DefaultCategory.objects.first()
        feedback_item = UserFeedback.objects.create(
            user=self.normal,
            category=UserFeedback.Category.GENERAL,
            subject="URL RBAC Probe",
            message="Feedback item for URL access test.",
        )

        for pattern in admin_panel_urlpatterns:
            name = f"administration:{pattern.name}"
            raw = str(pattern.pattern)
            kwargs = {}
            if "<int:pk>" in raw:
                if "categories" in raw:
                    pk_val = default_cat.pk
                elif "feedback" in raw:
                    pk_val = feedback_item.pk
                else:
                    pk_val = self.normal.pk
                kwargs = {"pk": pk_val}
            url = reverse(name, kwargs=kwargs)

            with self.subTest(url=url):
                self.client.logout()
                anon_resp = self.client.get(url)
                self.assertEqual(anon_resp.status_code, 302)
                self.assertIn(reverse("login"), anon_resp.url)

                self.client.force_login(self.normal)
                self.assertEqual(self.client.get(url).status_code, 404)

                self.client.force_login(self.staff)
                if pattern.name in action_names:
                    staff_get = self.client.get(url)
                    expected_get = 404 if pattern.name == "user_toggle_staff" else 405
                    self.assertEqual(staff_get.status_code, expected_get)
                else:
                    self.assertEqual(self.client.get(url).status_code, 200)

                self.client.force_login(self.superuser)
                if pattern.name in action_names:
                    self.assertEqual(self.client.get(url).status_code, 405)
                else:
                    self.assertEqual(self.client.get(url).status_code, 200)

    def test_post_actions_require_csrf_and_enforce_rules(self):
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.superuser)
        for name, kw in [
            ("administration:user_toggle_active", {"pk": self.normal.pk}),
            ("administration:user_toggle_staff", {"pk": self.normal.pk}),
        ]:
            resp = csrf_client.post(reverse(name, kwargs=kw))
            self.assertEqual(resp.status_code, 403)

        # Staff cannot toggle staff or modify superuser
        self.client.force_login(self.staff)
        r_staff = self.client.post(
            reverse("administration:user_toggle_staff", kwargs={"pk": self.normal.pk})
        )
        self.assertEqual(r_staff.status_code, 404)
        self.client.post(
            reverse("administration:user_toggle_active", kwargs={"pk": self.superuser.pk})
        )
        self.superuser.refresh_from_db()
        self.assertTrue(self.superuser.is_active)
        self.assertEqual(AdminActionLog.objects.count(), 0)

        # Cannot deactivate self
        self.client.force_login(self.superuser)
        self.client.post(
            reverse("administration:user_toggle_active", kwargs={"pk": self.superuser.pk})
        )
        self.superuser.refresh_from_db()
        self.assertTrue(self.superuser.is_active)
        self.assertEqual(AdminActionLog.objects.count(), 0)

        # Deactivate normal user -> cannot log in; 1 audit row
        self.client.post(
            reverse("administration:user_toggle_active", kwargs={"pk": self.normal.pk})
        )
        self.normal.refresh_from_db()
        self.assertFalse(self.normal.is_active)
        self.assertEqual(AdminActionLog.objects.count(), 1)
        self.client.logout()
        deact_login = self.client.post(
            reverse("login"), {"username": "p3_user", "password": "StrongPassword123!"}
        )
        self.assertEqual(deact_login.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_privacy_boundary_staff_and_django_admin(self):
        sal = Category.objects.get(user=self.normal, name="Salary", kind="income")
        tx = Transaction.objects.create(
            user=self.normal,
            kind=Transaction.Kind.INCOME,
            category=sal,
            amount=Decimal("73194.25"),
            date=timezone.localdate(),
            description="SECRET_MARKER_XYZ_999",
        )
        loan = Loan.objects.create(
            user=self.normal,
            name="SECRET_LOAN_XYZ",
            original_amount=Decimal("123456.00"),
            annual_rate=Decimal("10.00"),
            tenure_months=12,
            emi_amount=Decimal("10850.00"),
        )
        goal = Goal.objects.create(
            user=self.normal,
            name="SECRET_GOAL_XYZ",
            target_amount=Decimal("55000.00"),
        )
        inv = Investment.objects.create(
            user=self.normal,
            name="SECRET_INV_XYZ",
            category=Investment.CategoryChoice.INDEX,
        )

        # Financial models must not be registered in Django admin
        for model in (
            Transaction,
            Budget,
            RecurringItem,
            Category,
            Loan,
            Goal,
            Investment,
            FinancialProfile,
            AllocationPlan,
        ):
            self.assertNotIn(model, admin.site._registry)

        # Staff user cannot access Django admin and cannot access another user's records
        self.client.force_login(self.staff)
        adm_staff = self.client.get(reverse("admin:index"))
        self.assertNotEqual(adm_staff.status_code, 200)
        self.assertEqual(
            self.client.get(reverse("transaction_edit", kwargs={"pk": tx.pk})).status_code, 404
        )
        self.assertEqual(
            self.client.get(reverse("debt_detail", kwargs={"pk": loan.pk})).status_code, 404
        )
        self.assertEqual(
            self.client.get(reverse("goal_detail", kwargs={"pk": goal.pk})).status_code, 404
        )
        self.assertEqual(
            self.client.get(reverse("investment_detail", kwargs={"pk": inv.pk})).status_code, 404
        )

        # Neither staff nor superuser sees private descriptions/amounts in /staff/ or /admin/
        for actor in (self.staff, self.superuser):
            self.client.force_login(actor)
            urls = [
                reverse("administration:dashboard"),
                reverse("administration:user_list"),
                reverse("administration:defaults"),
                reverse("administration:category_list"),
                reverse("administration:audit_list"),
            ]
            if actor.is_superuser:
                urls.extend(
                    [
                        reverse("admin:index"),
                        reverse("admin:accounts_user_change", args=[self.normal.pk]),
                    ]
                )
            for u in urls:
                resp = self.client.get(u)
                self.assertEqual(resp.status_code, 200)
                self.assertNotContains(resp, "SECRET_MARKER_XYZ_999")
                self.assertNotContains(resp, "73,194.25")
                self.assertNotContains(resp, "73194")
                self.assertNotContains(resp, "SECRET_LOAN_XYZ")
                self.assertNotContains(resp, "SECRET_GOAL_XYZ")

    def test_defaults_and_categories_only_affect_new_accounts(self):
        before_profile = FinancialProfile.objects.get(user=self.normal)
        before_cats = list(Category.objects.filter(user=self.normal).values_list("name", "kind"))

        self.client.force_login(self.staff)
        # Validate out-of-range default rejected
        bad_def = self.client.post(
            reverse("administration:defaults"),
            {
                "emergency_months": "30",
                "retirement_years": "25",
                "high_interest_threshold_pct": "12",
                "wants_pct": "20",
                "debt_share_pct": "60",
                "inflation_pct": "6",
                "salary_growth_pct": "6",
                "expense_growth_pct": "6",
                "expected_return_pct": "10",
                "post_retirement_return_pct": "7",
            },
        )
        self.assertEqual(bad_def.status_code, 200)

        # Valid defaults update + category disable + add
        ok_def = self.client.post(
            reverse("administration:defaults"),
            {
                "emergency_months": "9",
                "retirement_years": "30",
                "high_interest_threshold_pct": "11.00",
                "wants_pct": "25.00",
                "debt_share_pct": "55.00",
                "inflation_pct": "8.25",
                "salary_growth_pct": "7.50",
                "expense_growth_pct": "6.50",
                "expected_return_pct": "11.50",
                "post_retirement_return_pct": "7.50",
            },
        )
        self.assertRedirects(ok_def, reverse("administration:defaults"))

        disabled_cat = DefaultCategory.objects.get(name="Entertainment", kind="expense")
        self.client.post(
            reverse("administration:category_toggle", kwargs={"pk": disabled_cat.pk})
        )
        added_cat = add_default_category(
            self.staff, name="Tax Reserve", kind=DefaultCategory.Kind.EXPENSE, is_essential=True
        )
        edited_cat = DefaultCategory.objects.get(name="Shopping", kind="expense")
        update_default_category(
            self.staff,
            edited_cat,
            name="Retail & Shopping",
            kind=DefaultCategory.Kind.EXPENSE,
            is_essential=False,
        )

        # Register a brand new user after changes
        self.client.logout()
        reg_resp = self.client.post(
            reverse("register"),
            {
                "username": "new_after_def",
                "email": "after@example.com",
                "password1": "StrongPassword123!",
                "password2": "StrongPassword123!",
            },
        )
        self.assertRedirects(reg_resp, reverse("onboarding"))
        new_user = User.objects.get(username="new_after_def")
        new_profile = FinancialProfile.objects.get(user=new_user)
        self.assertEqual(new_profile.emergency_months, 9)
        self.assertEqual(new_profile.retirement_years, 30)
        self.assertEqual(new_profile.inflation_pct, Decimal("8.25"))

        new_cat_names = set(Category.objects.filter(user=new_user).values_list("name", flat=True))
        self.assertIn("Tax Reserve", new_cat_names)
        self.assertIn("Retail & Shopping", new_cat_names)
        self.assertNotIn("Entertainment", new_cat_names)

        # Delete default category does not modify existing users
        delete_default_category(self.staff, added_cat)
        self.assertTrue(Category.objects.filter(user=new_user, name="Tax Reserve").exists())

        # Existing user before changes is untouched
        before_profile.refresh_from_db()
        self.assertEqual(before_profile.emergency_months, 6)
        self.assertEqual(
            list(Category.objects.filter(user=self.normal).values_list("name", "kind")),
            before_cats,
        )

    def test_createsuperuser_with_no_profile_login_and_dashboard_ok(self):
        # self.superuser has no FinancialProfile row
        self.assertFalse(FinancialProfile.objects.filter(user=self.superuser).exists())
        login_resp = self.client.post(
            reverse("login"),
            {"username": "p3_super", "password": "StrongPassword123!"},
        )
        self.assertRedirects(login_resp, reverse("administration:dashboard"))
        dash_resp = self.client.get(reverse("dashboard"))
        self.assertEqual(dash_resp.status_code, 200)

    def test_ensure_admin_command_idempotent_and_validation(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(CommandError):
                call_command("ensure_admin")

        out = io.StringIO()
        env_vals = {
            "ADMIN_USERNAME": "boot_admin",
            "ADMIN_EMAIL": "boot@example.com",
            "ADMIN_PASSWORD": "VerySecretBootPassword123!",
        }
        with patch.dict(os.environ, env_vals):
            call_command("ensure_admin", stdout=out)
            self.assertNotIn("VerySecretBootPassword123!", out.getvalue())
            u = User.objects.get(username="boot_admin")
            self.assertTrue(u.is_superuser and u.is_staff and u.is_active)

            # Second run updates email cleanly without duplicating
            os.environ["ADMIN_EMAIL"] = "boot2@example.com"
            call_command("ensure_admin", stdout=io.StringIO())
            u.refresh_from_db()
            self.assertEqual(u.email, "boot2@example.com")

    def test_staff_dashboard_and_user_list_query_bounds_with_50_users(self):
        User.objects.bulk_create(
            [
                User(
                    username=f"bulk_u_{i}",
                    email=f"bulk_{i}@example.com",
                    password="!",
                )
                for i in range(50)
            ]
        )
        self.client.force_login(self.superuser)
        with CaptureQueriesContext(connection) as ctx_dash:
            r1 = self.client.get(reverse("administration:dashboard"))
        self.assertEqual(r1.status_code, 200)
        self.assertLessEqual(len(ctx_dash), 18)

        with CaptureQueriesContext(connection) as ctx_users:
            r2 = self.client.get(reverse("administration:user_list"))
        self.assertEqual(r2.status_code, 200)
        self.assertLessEqual(len(ctx_users), 12)

    def test_unified_admin_urls_feedback_workflow_and_back_navigation(self):
        self.assertEqual(reverse("administration:dashboard"), "/admin/")
        self.assertEqual(reverse("admin:index"), "/dj-admin/")

        self.client.logout()
        self.assertEqual(
            self.client.get(reverse("feedback")).status_code,
            302,
        )

        other_user = User.objects.create_user(
            username="p3_other", email="p3other@example.com", password="StrongPassword123!"
        )
        FinancialProfile.objects.create(user=other_user, onboarding_completed=True)

        # User submits feedback and sees only their own submissions
        self.client.force_login(self.normal)
        self.assertEqual(self.client.get("/staff/").status_code, 404)
        post_fb = self.client.post(
            reverse("feedback"),
            {
                "category": UserFeedback.Category.BUG,
                "subject": "USER_A_PRIVATE_SUBJECT",
                "message": "Detailed bug steps from User A.",
            },
        )
        self.assertRedirects(post_fb, reverse("feedback"))
        fb = UserFeedback.objects.get(subject="USER_A_PRIVATE_SUBJECT")

        self.client.force_login(other_user)
        other_resp = self.client.get(reverse("feedback"))
        self.assertEqual(other_resp.status_code, 200)
        self.assertNotContains(other_resp, "USER_A_PRIVATE_SUBJECT")

        # Back button exists across features and is omitted on root dashboard
        for feature_url in ("/transactions/", "/budgets/", reverse("feedback")):
            r = self.client.get(feature_url)
            self.assertEqual(r.status_code, 200)
            self.assertContains(r, 'id="fp-back-btn"')
        self.assertNotContains(self.client.get(reverse("dashboard")), 'id="fp-back-btn"')

        # Admin reads and updates user feedback with audit logging; admin sidebar omits user menus
        self.client.force_login(self.staff)
        admin_dash = self.client.get(reverse("administration:dashboard"))
        self.assertEqual(admin_dash.status_code, 200)
        self.assertNotContains(admin_dash, "Cashflow &amp; Ledger")
        self.assertNotContains(admin_dash, 'href="/transactions/"')
        self.assertContains(admin_dash, "Admin Dashboard")

        fb_list = self.client.get(reverse("administration:feedback_list"))
        self.assertEqual(fb_list.status_code, 200)
        self.assertContains(fb_list, "USER_A_PRIVATE_SUBJECT")
        self.assertContains(fb_list, 'id="fp-back-btn"')

        upd = self.client.post(
            reverse("administration:feedback_update", kwargs={"pk": fb.pk}),
            {"status": UserFeedback.Status.RESOLVED, "admin_note": "Fixed in next patch."},
        )
        self.assertRedirects(upd, reverse("administration:feedback_list"))
        fb.refresh_from_db()
        self.assertEqual(fb.status, UserFeedback.Status.RESOLVED)
        self.assertEqual(fb.admin_note, "Fixed in next patch.")
        self.assertEqual(fb.reviewed_by, self.staff)
        self.assertTrue(
            AdminActionLog.objects.filter(
                action=AdminActionLog.Action.FEEDBACK_UPDATED, target_user=self.normal
            ).exists()
        )

    def test_admin_delete_user_guardrails_and_audit_log(self):
        # Cannot delete self or last active superuser, and non-superuser cannot delete admin
        with self.assertRaises(ValidationError):
            delete_user(self.superuser, self.superuser)
        with self.assertRaises(ValidationError):
            delete_user(self.staff, self.superuser)
        other_admin = User.objects.create_user(
            username="p3_other_admin",
            email="otheradmin@example.com",
            password="StrongPassword123!",
            is_staff=True,
        )
        with self.assertRaises(ValidationError):
            delete_user(self.staff, other_admin)

        # GET returns 405; CSRF-less POST returns 403; valid POST deletes user and writes audit
        self.client.force_login(self.staff)
        self.assertEqual(
            self.client.get(
                reverse("administration:user_delete", kwargs={"pk": self.normal.pk})
            ).status_code,
            405,
        )
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.superuser)
        self.assertEqual(
            csrf_client.post(
                reverse("administration:user_delete", kwargs={"pk": self.normal.pk})
            ).status_code,
            403,
        )

        resp = self.client.post(
            reverse("administration:user_delete", kwargs={"pk": self.normal.pk})
        )
        self.assertRedirects(resp, reverse("administration:user_list"))
        self.assertFalse(User.objects.filter(pk=self.normal.pk).exists())
        self.assertTrue(
            AdminActionLog.objects.filter(
                action=AdminActionLog.Action.USER_DELETED, detail="p3_user"
            ).exists()
        )
