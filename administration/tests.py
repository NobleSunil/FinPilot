from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone

from accounts.models import FinancialProfile
from administration.models import AdminActionLog, DefaultCategory, SystemDefaults
from administration.services import (
    add_default_category,
    delete_default_category,
    platform_stats,
    set_staff,
    set_user_active,
    toggle_default_category,
    update_default_category,
    update_defaults,
)
from finance.models import Category, Goal, Loan, Transaction
from finance.services import seed_default_categories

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
        with self.assertRaises(ValidationError):
            set_user_active(self.superuser, self.superuser, False)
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
        self.assertEqual(AdminActionLog.objects.count(), 0)

        set_user_active(self.staff, self.normal, False)
        self.normal.refresh_from_db()
        self.assertFalse(self.normal.is_active)
        self.assertEqual(AdminActionLog.objects.count(), 1)
        log = AdminActionLog.objects.first()
        self.assertEqual(log.action, AdminActionLog.Action.USER_DEACTIVATED)
        self.assertEqual(log.actor, self.staff)
        self.assertEqual(log.target_user, self.normal)

        set_staff(self.superuser, self.normal, True)
        self.normal.refresh_from_db()
        self.assertTrue(self.normal.is_staff)
        self.assertEqual(AdminActionLog.objects.count(), 2)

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
