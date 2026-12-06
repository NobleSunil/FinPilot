from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from accounts.models import FinancialProfile
from finance.models import Budget, Category, RecurringItem, Transaction
from finance.services import seed_default_categories


def _shift_month(year: int, month: int, delta: int) -> tuple[int, int]:
    total = year * 12 + (month - 1) + delta
    return total // 12, (total % 12) + 1


class Command(BaseCommand):
    help = "Seed an idempotent demo account with 3 months of sample personal finance data."

    @transaction.atomic
    def handle(self, *args, **options):
        user_model = get_user_model()
        user, created = user_model.objects.get_or_create(
            username="demo",
            defaults={"email": "demo@finpilot.local", "first_name": "Demo"},
        )
        if created:
            user.set_password("demo12345")
            user.save()

        profile, _ = FinancialProfile.objects.get_or_create(
            user=user,
            defaults={
                "opening_balance": Decimal("45000.00"),
                "risk_level": FinancialProfile.RiskLevel.MODERATE,
                "onboarding_completed": True,
            },
        )
        if not profile.onboarding_completed:
            profile.onboarding_completed = True
            profile.save(update_fields=["onboarding_completed"])

        seed_default_categories(user)
        cats = {
            (c.name, c.kind): c
            for c in Category.objects.filter(user=user)
        }

        RecurringItem.objects.get_or_create(
            user=user,
            name="Salary",
            kind=RecurringItem.Kind.INCOME,
            defaults={
                "amount": Decimal("85000.00"),
                "category": cats[("Salary", Category.Kind.INCOME)],
                "frequency": RecurringItem.Frequency.MONTHLY,
                "is_active": True,
            },
        )
        RecurringItem.objects.get_or_create(
            user=user,
            name="Apartment Rent",
            kind=RecurringItem.Kind.EXPENSE,
            defaults={
                "amount": Decimal("22000.00"),
                "category": cats[("Rent & Housing", Category.Kind.EXPENSE)],
                "frequency": RecurringItem.Frequency.MONTHLY,
                "is_active": True,
            },
        )
        RecurringItem.objects.get_or_create(
            user=user,
            name="Broadband & Streaming",
            kind=RecurringItem.Kind.EXPENSE,
            defaults={
                "amount": Decimal("1499.00"),
                "category": cats[("Subscriptions", Category.Kind.EXPENSE)],
                "frequency": RecurringItem.Frequency.MONTHLY,
                "is_active": True,
            },
        )

        today = timezone.localdate()

        if not Transaction.objects.filter(user=user).exists():
            sample_rows = [
                # (month_offset, day, kind, cat_name, cat_kind, amount, description)
                (-2, 1, "income", "Salary", "income", "85000.00", "Monthly salary"),
                (-2, 3, "expense", "Rent & Housing", "expense", "22000.00", "Monthly rent"),
                (-2, 6, "expense", "Food & Groceries", "expense", "7400.00", "Weekly groceries"),
                (-2, 10, "expense", "Utilities", "expense", "3100.00", "Electricity and water"),
                (-2, 14, "expense", "Transport", "expense", "2800.00", "Metro and fuel"),
                (-2, 18, "income", "Freelance", "income", "12000.00", "Weekend consulting"),
                (-2, 22, "expense", "Entertainment", "expense", "2400.00", "Movie and dinner"),
                (-1, 1, "income", "Salary", "income", "85000.00", "Monthly salary"),
                (-1, 3, "expense", "Rent & Housing", "expense", "22000.00", "Monthly rent"),
                (-1, 7, "expense", "Food & Groceries", "expense", "8200.00", "Monthly groceries"),
                (-1, 9, "expense", "Utilities", "expense", "3450.00", "Power and mobile"),
                (-1, 12, "expense", "Subscriptions", "expense", "1499.00", "Broadband and OTT"),
                (-1, 16, "expense", "Health", "expense", "1800.00", "Pharmacy and checkup"),
                (-1, 21, "expense", "Shopping", "expense", "4600.00", "Workwear"),
                (-1, 25, "expense", "Transport", "expense", "2650.00", "Cab rides and fuel"),
                (0, 1, "income", "Salary", "income", "85000.00", "Monthly salary"),
                (0, 2, "expense", "Rent & Housing", "expense", "22000.00", "Monthly rent"),
                (0, 4, "expense", "Food & Groceries", "expense", "6800.00", "Weekly groceries"),
                (0, 5, "expense", "Utilities", "expense", "2950.00", "Electricity bill"),
                (0, 6, "expense", "Transport", "expense", "2100.00", "Commute pass and fuel"),
                (0, 6, "expense", "Subscriptions", "expense", "1499.00", "Broadband and OTT"),
                (0, 7, "expense", "Entertainment", "expense", "1900.00", "Weekend outing"),
            ]
            to_create = []
            for offset, day, kind, cat_name, cat_kind, amount, desc in sample_rows:
                y, m = _shift_month(today.year, today.month, offset)
                tx_day = min(day, today.day) if offset == 0 else day
                to_create.append(
                    Transaction(
                        user=user,
                        kind=kind,
                        category=cats[(cat_name, cat_kind)],
                        amount=Decimal(amount),
                        date=date(y, m, tx_day),
                        description=desc,
                    )
                )
            Transaction.objects.bulk_create(to_create)

        current_month = today.replace(day=1)
        budget_targets = [
            ("Rent & Housing", "22000.00"),
            ("Food & Groceries", "9000.00"),
            ("Utilities", "3500.00"),
            ("Transport", "3000.00"),
            ("Entertainment", "2000.00"),
        ]
        for cat_name, limit in budget_targets:
            Budget.objects.get_or_create(
                user=user,
                category=cats[(cat_name, Category.Kind.EXPENSE)],
                month=current_month,
                defaults={"limit_amount": Decimal(limit)},
            )

        self.stdout.write(self.style.SUCCESS("Demo data seeded for user 'demo'."))
