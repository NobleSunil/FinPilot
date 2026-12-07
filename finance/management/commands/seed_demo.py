from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from accounts.models import FinancialProfile
from administration.models import AdminActionLog, UserFeedback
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
        profile.current_age = 24
        profile.retirement_age = 58
        profile.save(update_fields=["onboarding_completed", "current_age", "retirement_age"])

        seed_default_categories(user)
        cats = {(c.name, c.kind): c for c in Category.objects.filter(user=user)}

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

        if not Transaction.objects.filter(
            user=user,
            kind__in=[Transaction.Kind.INCOME, Transaction.Kind.EXPENSE],
        ).exists():
            sample_rows = [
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

        # Phase 2A Demo Loans, Goals, Investments & Transfers
        car_loan, _ = Loan.objects.get_or_create(
            user=user,
            name="Car Loan",
            defaults={
                "original_amount": Decimal("450000.00"),
                "annual_rate": Decimal("9.50"),
                "tenure_months": 48,
                "opening_outstanding": Decimal("320000.00"),
                "tracking_start": date(*_shift_month(today.year, today.month, -2), 1),
            },
        )
        edu_loan, _ = Loan.objects.get_or_create(
            user=user,
            name="Education Loan",
            defaults={
                "original_amount": Decimal("200000.00"),
                "annual_rate": Decimal("14.50"),
                "tenure_months": 36,
                "opening_outstanding": Decimal("140000.00"),
                "tracking_start": date(*_shift_month(today.year, today.month, -2), 1),
            },
        )
        if edu_loan.annual_rate < Decimal("12.00"):
            edu_loan.annual_rate = Decimal("14.50")
            edu_loan.save(update_fields=["annual_rate"])

        emg_goal, _ = Goal.objects.get_or_create(
            user=user,
            goal_type=Goal.GoalType.EMERGENCY,
            is_active=True,
            defaults={
                "name": "Emergency Fund",
                "target_amount": Decimal("210000.00"),
                "priority": Goal.Priority.HIGH,
                "initial_saved": Decimal("60000.00"),
            },
        )
        laptop_goal, _ = Goal.objects.get_or_create(
            user=user,
            name="Laptop Upgrade",
            defaults={
                "goal_type": Goal.GoalType.GENERAL,
                "target_amount": Decimal("90000.00"),
                "target_date": date(*_shift_month(today.year, today.month, 8), 1),
                "priority": Goal.Priority.MEDIUM,
                "initial_saved": Decimal("20000.00"),
            },
        )
        Goal.objects.get_or_create(
            user=user,
            name="Goa Trip",
            defaults={
                "goal_type": Goal.GoalType.TRAVEL,
                "target_amount": Decimal("45000.00"),
                "target_date": date(*_shift_month(today.year, today.month, 5), 1),
                "priority": Goal.Priority.LOW,
                "initial_saved": Decimal("10000.00"),
            },
        )

        index_inv, _ = Investment.objects.get_or_create(
            user=user,
            name="Nifty 50 Index SIP",
            defaults={
                "category": Investment.CategoryChoice.INDEX,
                "initial_invested": Decimal("80000.00"),
                "current_value": Decimal("112000.00"),
                "started_on": date(*_shift_month(today.year, today.month, -2), 1),
            },
        )
        ppf_inv, _ = Investment.objects.get_or_create(
            user=user,
            name="PPF Account",
            defaults={
                "category": Investment.CategoryChoice.PPF,
                "initial_invested": Decimal("50000.00"),
                "current_value": Decimal("56500.00"),
                "started_on": date(*_shift_month(today.year, today.month, -2), 1),
            },
        )

        if not Transaction.objects.filter(user=user, kind=Transaction.Kind.TRANSFER).exists():
            transfer_rows = []
            for offset in (-2, -1, 0):
                y, m = _shift_month(today.year, today.month, offset)
                rep_day = min(5, today.day) if offset == 0 else 5
                contrib_day = min(6, today.day) if offset == 0 else 6
                transfer_rows.extend(
                    [
                        Transaction(
                            user=user,
                            kind=Transaction.Kind.TRANSFER,
                            loan=car_loan,
                            amount=car_loan.emi_amount,
                            date=date(y, m, rep_day),
                            description="Car Loan EMI",
                        ),
                        Transaction(
                            user=user,
                            kind=Transaction.Kind.TRANSFER,
                            loan=edu_loan,
                            amount=edu_loan.emi_amount,
                            date=date(y, m, rep_day),
                            description="Education Loan EMI",
                        ),
                        Transaction(
                            user=user,
                            kind=Transaction.Kind.TRANSFER,
                            goal=emg_goal,
                            amount=Decimal("8000.00"),
                            date=date(y, m, contrib_day),
                            description="Emergency fund monthly transfer",
                        ),
                        Transaction(
                            user=user,
                            kind=Transaction.Kind.TRANSFER,
                            goal=laptop_goal,
                            amount=Decimal("5000.00"),
                            date=date(y, m, contrib_day),
                            description="Laptop goal transfer",
                        ),
                        Transaction(
                            user=user,
                            kind=Transaction.Kind.TRANSFER,
                            investment=index_inv,
                            amount=Decimal("6000.00"),
                            date=date(y, m, contrib_day),
                            description="Monthly Index SIP",
                        ),
                        Transaction(
                            user=user,
                            kind=Transaction.Kind.TRANSFER,
                            investment=ppf_inv,
                            amount=Decimal("3000.00"),
                            date=date(y, m, contrib_day),
                            description="Monthly PPF contribution",
                        ),
                    ]
                )
            Transaction.objects.bulk_create(transfer_rows)

        manager_user, mgr_created = user_model.objects.get_or_create(
            username="manager",
            defaults={
                "email": "manager@finpilot.local",
                "first_name": "Manager",
                "is_staff": True,
                "is_superuser": False,
                "is_active": True,
            },
        )
        if mgr_created or not manager_user.is_staff or manager_user.is_superuser:
            manager_user.is_staff = True
            manager_user.is_superuser = False
            manager_user.is_active = True
            if mgr_created:
                manager_user.set_password("manager12345")
            manager_user.save()

        if AdminActionLog.objects.count() == 0:
            AdminActionLog.objects.create(
                actor=manager_user,
                action=AdminActionLog.Action.DEFAULTS_UPDATED,
                detail="inflation_pct, expected_return_pct",
            )
            AdminActionLog.objects.create(
                actor=manager_user,
                action=AdminActionLog.Action.CATEGORY_ADDED,
                detail="Health (expense)",
            )
            AdminActionLog.objects.create(
                actor=manager_user,
                action=AdminActionLog.Action.USER_ACTIVATED,
                target_user=user,
                detail=user.username,
            )

        if UserFeedback.objects.count() == 0:
            UserFeedback.objects.create(
                user=user,
                category=UserFeedback.Category.FEATURE,
                subject="CSV export for monthly reports",
                message=(
                    "It would be helpful to export monthly spending summaries to CSV "
                    "alongside PDF printing."
                ),
                status=UserFeedback.Status.NEW,
            )
            UserFeedback.objects.create(
                user=user,
                category=UserFeedback.Category.GENERAL,
                subject="Clean salary allocation breakdown",
                message=(
                    "The 8-step waterfall makes EMI and emergency fund priorities "
                    "very easy to understand."
                ),
                status=UserFeedback.Status.REVIEWED,
                reviewed_by=manager_user,
                admin_note="Thanks! Noted for our upcoming release.",
            )

        self.stdout.write(self.style.SUCCESS("Demo data seeded for user 'demo'."))
