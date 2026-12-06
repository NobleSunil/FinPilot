import calendar
from datetime import date
from decimal import Decimal

from django.db.models import QuerySet, Sum
from django.db.models.functions import Coalesce, TruncMonth
from django.utils import timezone

from accounts.models import FinancialProfile
from finance.models import Budget, Category, RecurringItem, Transaction
from planning.calculators.basic import budget_utilisation, monthly_equivalent, savings_rate

DEFAULT_CATEGORIES = [
    ("Salary", Category.Kind.INCOME, False),
    ("Freelance", Category.Kind.INCOME, False),
    ("Other Income", Category.Kind.INCOME, False),
    ("Rent & Housing", Category.Kind.EXPENSE, True),
    ("Food & Groceries", Category.Kind.EXPENSE, True),
    ("Transport", Category.Kind.EXPENSE, True),
    ("Utilities", Category.Kind.EXPENSE, True),
    ("Health", Category.Kind.EXPENSE, True),
    ("Education", Category.Kind.EXPENSE, False),
    ("Subscriptions", Category.Kind.EXPENSE, False),
    ("Shopping", Category.Kind.EXPENSE, False),
    ("Entertainment", Category.Kind.EXPENSE, False),
    ("Other", Category.Kind.EXPENSE, False),
]


def seed_default_categories(user) -> None:
    """Create default income and expense categories for a user (idempotent)."""
    for name, kind, is_essential in DEFAULT_CATEGORIES:
        Category.objects.get_or_create(
            user=user,
            name=name,
            kind=kind,
            defaults={"is_essential": is_essential},
        )


def filter_transactions(
    user,
    *,
    q: str = "",
    kind: str = "",
    category_id: str = "",
    date_from: date | None = None,
    date_to: date | None = None,
) -> tuple[QuerySet[Transaction], dict[str, Decimal]]:
    """Return user's filtered transactions and filtered income/expense totals."""
    qs = Transaction.objects.filter(user=user).select_related("category")
    if q:
        qs = qs.filter(description__icontains=q.strip())
    if kind in {Transaction.Kind.INCOME, Transaction.Kind.EXPENSE, Transaction.Kind.TRANSFER}:
        qs = qs.filter(kind=kind)
    if category_id and category_id.isdigit():
        qs = qs.filter(category_id=int(category_id))
    if date_from:
        qs = qs.filter(date__gte=date_from)
    if date_to:
        qs = qs.filter(date__lte=date_to)

    totals = qs.aggregate(
        income=Coalesce(
            Sum("amount", filter=SumFilter.income()),
            Decimal("0.00"),
        ),
        expense=Coalesce(
            Sum("amount", filter=SumFilter.expense()),
            Decimal("0.00"),
        ),
    )
    return qs, totals


class SumFilter:
    """Small namespace for reusable conditional aggregation Q filters."""

    @staticmethod
    def income():
        from django.db.models import Q

        return Q(kind=Transaction.Kind.INCOME)

    @staticmethod
    def expense():
        from django.db.models import Q

        return Q(kind=Transaction.Kind.EXPENSE)


def get_budget_summary(user, month_date: date) -> dict:
    """Return monthly budget rows and total limit/spent/utilisation for a user."""
    month_first = month_date.replace(day=1)
    budgets = (
        Budget.objects.filter(user=user, month=month_first)
        .select_related("category")
        .order_by("category__name")
    )
    spent_rows = (
        Transaction.objects.filter(
            user=user,
            kind=Transaction.Kind.EXPENSE,
            date__year=month_first.year,
            date__month=month_first.month,
        )
        .values("category_id")
        .annotate(total=Coalesce(Sum("amount"), Decimal("0.00")))
    )
    spent_by_cat = {row["category_id"]: row["total"] for row in spent_rows}

    rows = []
    total_limit = Decimal("0.00")
    total_spent = Decimal("0.00")
    for budget in budgets:
        spent = spent_by_cat.get(budget.category_id, Decimal("0.00"))
        util = budget_utilisation(spent, budget.limit_amount)
        rows.append(
            {
                "budget": budget,
                "category": budget.category,
                "limit_amount": budget.limit_amount,
                "spent": spent,
                "utilisation": util,
            }
        )
        total_limit += budget.limit_amount
        total_spent += spent

    return {
        "month": month_first,
        "rows": rows,
        "total_limit": total_limit,
        "total_spent": total_spent,
        "total_utilisation": budget_utilisation(total_spent, total_limit),
    }


def get_recurring_summary(user) -> dict:
    """Return recurring items with monthly equivalents and active totals."""
    items = RecurringItem.objects.filter(user=user).select_related("category")
    rows = []
    active_income_monthly = Decimal("0.00")
    active_expense_monthly = Decimal("0.00")

    for item in items:
        monthly_eq = monthly_equivalent(item.amount, item.frequency)
        rows.append({"item": item, "monthly_equivalent": monthly_eq})
        if item.is_active:
            if item.kind == RecurringItem.Kind.INCOME:
                active_income_monthly += monthly_eq
            else:
                active_expense_monthly += monthly_eq

    return {
        "rows": rows,
        "active_income_monthly": active_income_monthly,
        "active_expense_monthly": active_expense_monthly,
    }


def _shift_month(year: int, month: int, delta: int) -> tuple[int, int]:
    total_months = year * 12 + (month - 1) + delta
    return total_months // 12, (total_months % 12) + 1


def get_dashboard_summary(user, today: date | None = None) -> dict:
    """Aggregate current-month metrics, cash balance, and chart series for dashboard."""
    today = today or timezone.localdate()
    month_first = today.replace(day=1)
    profile, _ = FinancialProfile.objects.get_or_create(user=user)

    month_txs = Transaction.objects.filter(
        user=user,
        date__year=today.year,
        date__month=today.month,
    )
    month_totals = month_txs.aggregate(
        income=Coalesce(Sum("amount", filter=SumFilter.income()), Decimal("0.00")),
        expense=Coalesce(Sum("amount", filter=SumFilter.expense()), Decimal("0.00")),
    )
    month_income = month_totals["income"]
    month_expense = month_totals["expense"]
    surplus = month_income - month_expense
    month_savings_rate = savings_rate(month_income, month_expense)

    essential_spending = month_txs.filter(
        kind=Transaction.Kind.EXPENSE,
        category__is_essential=True,
    ).aggregate(total=Coalesce(Sum("amount"), Decimal("0.00")))["total"]

    all_totals = Transaction.objects.filter(user=user).aggregate(
        income=Coalesce(Sum("amount", filter=SumFilter.income()), Decimal("0.00")),
        expense=Coalesce(Sum("amount", filter=SumFilter.expense()), Decimal("0.00")),
    )
    cash_balance = profile.opening_balance + all_totals["income"] - all_totals["expense"]

    budget_summary = get_budget_summary(user, month_first)

    cat_rows = (
        month_txs.filter(kind=Transaction.Kind.EXPENSE)
        .values("category__name")
        .annotate(total=Coalesce(Sum("amount"), Decimal("0.00")))
        .order_by("-total")
    )
    expense_by_category = {
        "labels": [row["category__name"] for row in cat_rows],
        "values": [float(row["total"]) for row in cat_rows],
    }

    start_year, start_month = _shift_month(today.year, today.month, -5)
    six_month_start = date(start_year, start_month, 1)
    last_day = calendar.monthrange(today.year, today.month)[1]
    month_end = date(today.year, today.month, last_day)

    monthly_agg = (
        Transaction.objects.filter(
            user=user,
            kind__in=[Transaction.Kind.INCOME, Transaction.Kind.EXPENSE],
            date__gte=six_month_start,
            date__lte=month_end,
        )
        .annotate(tx_month=TruncMonth("date"))
        .values("tx_month", "kind")
        .annotate(total=Coalesce(Sum("amount"), Decimal("0.00")))
    )
    month_map: dict[tuple[int, int, str], Decimal] = {
        (row["tx_month"].year, row["tx_month"].month, row["kind"]): row["total"]
        for row in monthly_agg
    }

    labels = []
    income_series = []
    expense_series = []
    for offset in range(-5, 1):
        y, m = _shift_month(today.year, today.month, offset)
        labels.append(date(y, m, 1).strftime("%b %Y"))
        income_series.append(float(month_map.get((y, m, Transaction.Kind.INCOME), Decimal("0.00"))))
        expense_series.append(
            float(month_map.get((y, m, Transaction.Kind.EXPENSE), Decimal("0.00")))
        )

    six_month_series = {
        "labels": labels,
        "income": income_series,
        "expense": expense_series,
    }

    has_transactions = Transaction.objects.filter(user=user).exists()

    return {
        "month_label": month_first.strftime("%B %Y"),
        "income": month_income,
        "expense": month_expense,
        "surplus": surplus,
        "savings_rate": month_savings_rate,
        "cash_balance": cash_balance,
        "essential_spending": essential_spending,
        "overall_budget_utilisation": budget_summary["total_utilisation"],
        "has_budgets": bool(budget_summary["rows"]),
        "has_transactions": has_transactions,
        "expense_by_category": expense_by_category,
        "six_month_series": six_month_series,
    }
