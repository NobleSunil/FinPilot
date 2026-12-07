import calendar
from collections import defaultdict
from datetime import date
from decimal import Decimal

from django.db.models import Q, QuerySet, Sum
from django.db.models.functions import Coalesce, TruncMonth
from django.utils import timezone

from accounts.models import FinancialProfile
from finance.models import Budget, Category, Goal, Investment, Loan, RecurringItem, Transaction
from planning.calculators.basic import (
    budget_utilisation,
    mean_amount,
    monthly_equivalent,
    savings_rate,
)
from planning.calculators.goals import (
    emergency_coverage_months,
    months_to_goal,
    required_monthly,
)
from planning.calculators.growth import gain_pct
from planning.calculators.loans import amortisation_schedule, apply_repayments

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
    qs = Transaction.objects.filter(user=user).select_related(
        "category", "loan", "goal", "investment"
    )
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
            Sum("amount", filter=Q(kind=Transaction.Kind.INCOME)),
            Decimal("0.00"),
        ),
        expense=Coalesce(
            Sum("amount", filter=Q(kind=Transaction.Kind.EXPENSE)),
            Decimal("0.00"),
        ),
    )
    return qs, totals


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


def _build_loan_status(loan: Loan, transfers: list[tuple[date, Decimal]]) -> dict:
    applied = apply_repayments(loan.opening_outstanding, loan.annual_rate, transfers)
    outstanding = applied["outstanding"]
    sched = amortisation_schedule(outstanding, loan.annual_rate, loan.emi_amount)
    remaining_months = sched["summary"]["months"] if sched["summary"]["paid_off"] else None
    paid_pct = budget_utilisation(applied["principal_paid"], loan.opening_outstanding)
    return {
        "loan": loan,
        "outstanding": outstanding,
        "principal_paid": applied["principal_paid"],
        "interest_paid": applied["interest_paid"],
        "remaining_months": remaining_months,
        "paid_off_in_schedule": sched["summary"]["paid_off"],
        "is_closed": outstanding <= Decimal("0.00"),
        "paid_pct": paid_pct,
        "history": applied["history"],
        "schedule": sched,
    }


def loan_status(loan: Loan) -> dict:
    """Compute live loan outstanding, interest/principal paid, and remaining months."""
    transfers = list(
        Transaction.objects.filter(
            user_id=loan.user_id,
            kind=Transaction.Kind.TRANSFER,
            loan=loan,
        )
        .order_by("date", "id")
        .values_list("date", "amount")
    )
    return _build_loan_status(loan, transfers)


def list_loan_statuses(user) -> list[dict]:
    """Compute loan_status for all of a user's loans in 2 queries total."""
    loans = list(Loan.objects.filter(user=user))
    if not loans:
        return []
    transfers_by_loan: dict[int, list[tuple[date, Decimal]]] = defaultdict(list)
    for loan_id, tx_date, amount in (
        Transaction.objects.filter(
            user=user,
            kind=Transaction.Kind.TRANSFER,
            loan__isnull=False,
        )
        .order_by("date", "id")
        .values_list("loan_id", "date", "amount")
    ):
        transfers_by_loan[loan_id].append((tx_date, amount))
    return [_build_loan_status(ln, transfers_by_loan[ln.id]) for ln in loans]


def _build_goal_status(
    goal: Goal,
    linked_total: Decimal,
    recent_totals: list[Decimal],
    today: date,
) -> dict:
    saved = goal.initial_saved + linked_total
    percent = budget_utilisation(saved, goal.target_amount)

    req_monthly = None
    if goal.target_date:
        months_diff = (goal.target_date.year - today.year) * 12 + (
            goal.target_date.month - today.month
        )
        months_until = max(1, months_diff)
        req_monthly = required_monthly(goal.target_amount, saved, months_until)

    avg_contrib = mean_amount(recent_totals)
    eta_months = months_to_goal(goal.target_amount, saved, avg_contrib)

    return {
        "goal": goal,
        "saved": saved,
        "linked_transfers": linked_total,
        "percent": percent,
        "required_monthly": req_monthly,
        "avg_recent_contribution": avg_contrib,
        "months_to_goal": eta_months,
    }


def goal_status(goal: Goal, today: date | None = None) -> dict:
    """Compute live saved amount, progress %, required monthly, and ETA months."""
    today = today or timezone.localdate()
    linked_total = (
        Transaction.objects.filter(
            user_id=goal.user_id,
            kind=Transaction.Kind.TRANSFER,
            goal=goal,
        ).aggregate(total=Coalesce(Sum("amount"), Decimal("0.00")))["total"]
    )
    recent_months = (
        Transaction.objects.filter(
            user_id=goal.user_id,
            kind=Transaction.Kind.TRANSFER,
            goal=goal,
        )
        .annotate(m=TruncMonth("date"))
        .values("m")
        .annotate(total=Coalesce(Sum("amount"), Decimal("0.00")))
        .order_by("-m")[:3]
    )
    return _build_goal_status(
        goal, linked_total, [row["total"] for row in recent_months], today
    )


def list_goal_statuses(user, today: date | None = None) -> list[dict]:
    """Compute goal_status for all of a user's goals in 2 queries total."""
    today = today or timezone.localdate()
    goals = list(Goal.objects.filter(user=user))
    if not goals:
        return []
    monthly_rows = (
        Transaction.objects.filter(
            user=user,
            kind=Transaction.Kind.TRANSFER,
            goal__isnull=False,
        )
        .annotate(m=TruncMonth("date"))
        .values("goal_id", "m")
        .annotate(total=Coalesce(Sum("amount"), Decimal("0.00")))
        .order_by("goal_id", "-m")
    )
    totals_by_goal: dict[int, Decimal] = defaultdict(lambda: Decimal("0.00"))
    recent_by_goal: dict[int, list[Decimal]] = defaultdict(list)
    for row in monthly_rows:
        gid = row["goal_id"]
        totals_by_goal[gid] += row["total"]
        if len(recent_by_goal[gid]) < 3:
            recent_by_goal[gid].append(row["total"])
    return [
        _build_goal_status(g, totals_by_goal[g.id], recent_by_goal[g.id], today)
        for g in goals
    ]


def _build_investment_status(investment: Investment, linked_total: Decimal) -> dict:
    invested = investment.initial_invested + linked_total
    value = investment.current_value if investment.current_value is not None else invested
    gain_loss = value - invested
    return {
        "investment": investment,
        "invested": invested,
        "linked_transfers": linked_total,
        "value": value,
        "gain_loss": gain_loss,
        "gain_loss_pct": gain_pct(invested, value),
    }


def investment_status(investment: Investment) -> dict:
    """Compute live invested capital, current valuation, and gain/loss metrics."""
    linked_total = (
        Transaction.objects.filter(
            user_id=investment.user_id,
            kind=Transaction.Kind.TRANSFER,
            investment=investment,
        ).aggregate(total=Coalesce(Sum("amount"), Decimal("0.00")))["total"]
    )
    return _build_investment_status(investment, linked_total)


def list_investment_statuses(user) -> list[dict]:
    """Compute investment_status for all of a user's investments in 2 queries total."""
    investments = list(Investment.objects.filter(user=user))
    if not investments:
        return []
    totals = {
        row["investment_id"]: row["total"]
        for row in Transaction.objects.filter(
            user=user,
            kind=Transaction.Kind.TRANSFER,
            investment__isnull=False,
        )
        .values("investment_id")
        .annotate(total=Coalesce(Sum("amount"), Decimal("0.00")))
    }
    return [
        _build_investment_status(inv, totals.get(inv.id, Decimal("0.00")))
        for inv in investments
    ]


def avg_monthly_essential(user) -> Decimal:
    """Average essential spending over the last 3 months with data; fallback to recurring."""
    monthly_rows = list(
        Transaction.objects.filter(
            user=user,
            kind=Transaction.Kind.EXPENSE,
            category__is_essential=True,
        )
        .annotate(m=TruncMonth("date"))
        .values("m")
        .annotate(total=Coalesce(Sum("amount"), Decimal("0.00")))
        .order_by("-m")[:3]
    )
    if monthly_rows:
        return mean_amount([row["total"] for row in monthly_rows])

    essential_recurring = RecurringItem.objects.filter(
        user=user,
        kind=RecurringItem.Kind.EXPENSE,
        is_active=True,
        category__is_essential=True,
    )
    return sum(
        (monthly_equivalent(item.amount, item.frequency) for item in essential_recurring),
        Decimal("0.00"),
    )


def _loan_interest_by_month(user) -> dict[tuple[int, int], Decimal]:
    """Return { (year, month): total loan interest paid } across all user loans."""
    by_month: dict[tuple[int, int], Decimal] = defaultdict(lambda: Decimal("0.00"))
    for st in list_loan_statuses(user):
        for entry in st["history"]:
            key = (entry["date"].year, entry["date"].month)
            by_month[key] += entry["interest"]
    return by_month


def avg_monthly_surplus(user) -> Decimal:
    """Average monthly (income - expense - loan interest) over the last 3 active months."""
    tx_rows = (
        Transaction.objects.filter(
            user=user,
            kind__in=[Transaction.Kind.INCOME, Transaction.Kind.EXPENSE],
        )
        .annotate(m=TruncMonth("date"))
        .values("m", "kind")
        .annotate(total=Coalesce(Sum("amount"), Decimal("0.00")))
    )
    income_by_m: dict[tuple[int, int], Decimal] = defaultdict(lambda: Decimal("0.00"))
    expense_by_m: dict[tuple[int, int], Decimal] = defaultdict(lambda: Decimal("0.00"))
    for row in tx_rows:
        key = (row["m"].year, row["m"].month)
        if row["kind"] == Transaction.Kind.INCOME:
            income_by_m[key] = row["total"]
        else:
            expense_by_m[key] = row["total"]

    interest_by_m = _loan_interest_by_month(user)
    all_months = sorted(
        set(income_by_m.keys()) | set(expense_by_m.keys()) | set(interest_by_m.keys()),
        reverse=True,
    )[:3]

    if not all_months:
        return Decimal("0.00")

    surpluses = [
        income_by_m[m] - expense_by_m[m] - interest_by_m[m]
        for m in all_months
    ]
    return mean_amount(surpluses)


def get_net_worth_snapshot(user, today: date | None = None) -> dict:
    """Compute today's live cash balance, assets, debt, net worth, and emergency coverage."""
    today = today or timezone.localdate()
    profile, _ = FinancialProfile.objects.get_or_create(user=user)

    all_totals = Transaction.objects.filter(user=user).aggregate(
        income=Coalesce(Sum("amount", filter=Q(kind=Transaction.Kind.INCOME)), Decimal("0.00")),
        expense=Coalesce(Sum("amount", filter=Q(kind=Transaction.Kind.EXPENSE)), Decimal("0.00")),
        transfers=Coalesce(
            Sum("amount", filter=Q(kind=Transaction.Kind.TRANSFER)),
            Decimal("0.00"),
        ),
    )
    cash_balance = (
        profile.opening_balance
        + all_totals["income"]
        - all_totals["expense"]
        - all_totals["transfers"]
    )

    loan_statuses = list_loan_statuses(user)
    goal_statuses = list_goal_statuses(user, today=today)
    investment_statuses = list_investment_statuses(user)

    total_loan_outstanding = sum(
        (st["outstanding"] for st in loan_statuses),
        Decimal("0.00"),
    )
    total_goal_saved = sum(
        (st["saved"] for st in goal_statuses),
        Decimal("0.00"),
    )
    total_investment_value = sum(
        (st["value"] for st in investment_statuses),
        Decimal("0.00"),
    )
    net_worth = (
        cash_balance + total_goal_saved + total_investment_value - total_loan_outstanding
    )

    emergency_saved = next(
        (
            st["saved"]
            for st in goal_statuses
            if st["goal"].goal_type == Goal.GoalType.EMERGENCY and st["goal"].is_active
        ),
        Decimal("0.00"),
    )
    avg_essential = avg_monthly_essential(user)
    emergency_coverage = emergency_coverage_months(emergency_saved, avg_essential)

    return {
        "as_of": today,
        "cash_balance": cash_balance,
        "total_debt_outstanding": total_loan_outstanding,
        "total_goal_saved": total_goal_saved,
        "total_investment_value": total_investment_value,
        "net_worth": net_worth,
        "emergency_saved": emergency_saved,
        "emergency_coverage": emergency_coverage,
        "emergency_target_months": profile.emergency_months,
    }


def get_dashboard_summary(user, today: date | None = None) -> dict:
    """Aggregate current-month metrics, net worth, cash balance, and chart series.

    Formulas:
    - cash_balance = opening_balance + all income - all expense - all transfers
    - savings_rate base spending = current month expenses + current month loan interest_paid
    - net_worth = cash_balance + total_goal_saved + total_investment_value - total_loan_outstanding
    """
    today = today or timezone.localdate()
    month_first = today.replace(day=1)

    month_txs = Transaction.objects.filter(
        user=user,
        date__year=today.year,
        date__month=today.month,
    )
    month_totals = month_txs.aggregate(
        income=Coalesce(Sum("amount", filter=Q(kind=Transaction.Kind.INCOME)), Decimal("0.00")),
        expense=Coalesce(Sum("amount", filter=Q(kind=Transaction.Kind.EXPENSE)), Decimal("0.00")),
    )
    month_income = month_totals["income"]
    month_expense = month_totals["expense"]

    interest_by_m = _loan_interest_by_month(user)
    month_interest = interest_by_m.get((today.year, today.month), Decimal("0.00"))
    month_spending = month_expense + month_interest
    surplus = month_income - month_spending
    month_savings_rate = savings_rate(month_income, month_spending)

    essential_spending = month_txs.filter(
        kind=Transaction.Kind.EXPENSE,
        category__is_essential=True,
    ).aggregate(total=Coalesce(Sum("amount"), Decimal("0.00")))["total"]

    nw = get_net_worth_snapshot(user, today=today)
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
        "loan_interest_paid": month_interest,
        "surplus": surplus,
        "savings_rate": month_savings_rate,
        "cash_balance": nw["cash_balance"],
        "essential_spending": essential_spending,
        "overall_budget_utilisation": budget_summary["total_utilisation"],
        "has_budgets": bool(budget_summary["rows"]),
        "has_transactions": has_transactions,
        "total_debt_outstanding": nw["total_debt_outstanding"],
        "total_goal_saved": nw["total_goal_saved"],
        "total_investment_value": nw["total_investment_value"],
        "net_worth": nw["net_worth"],
        "emergency_coverage": nw["emergency_coverage"],
        "emergency_target_months": nw["emergency_target_months"],
        "expense_by_category": expense_by_category,
        "six_month_series": six_month_series,
    }


def _category_breakdown(tx_qs, kind: str, total_amount: Decimal) -> list[dict]:
    rows = (
        tx_qs.filter(kind=kind)
        .values("category__name")
        .annotate(total=Coalesce(Sum("amount"), Decimal("0.00")))
        .order_by("-total", "category__name")
    )
    return [
        {
            "name": row["category__name"] or "Uncategorized",
            "amount": row["total"],
            "share": budget_utilisation(row["total"], total_amount),
        }
        for row in rows
    ]


def get_report_years(user, today: date | None = None) -> list[int]:
    """Return sorted descending years with transaction or budget data."""
    today = today or timezone.localdate()
    tx_years = {d.year for d in Transaction.objects.filter(user=user).dates("date", "year")}
    budget_years = {d.year for d in Budget.objects.filter(user=user).dates("month", "year")}
    years = sorted(tx_years | budget_years, reverse=True)
    return years or [today.year]


def get_monthly_report_data(user, month_date: date, today: date | None = None) -> dict:
    """Assemble full monthly financial report data reusing existing services."""
    today = today or timezone.localdate()
    month_first = month_date.replace(day=1)
    month_txs = Transaction.objects.filter(
        user=user,
        date__year=month_first.year,
        date__month=month_first.month,
    )
    totals = month_txs.aggregate(
        income=Coalesce(Sum("amount", filter=Q(kind=Transaction.Kind.INCOME)), Decimal("0.00")),
        expense=Coalesce(Sum("amount", filter=Q(kind=Transaction.Kind.EXPENSE)), Decimal("0.00")),
    )
    income = totals["income"]
    expense = totals["expense"]
    interest_paid = _loan_interest_by_month(user).get(
        (month_first.year, month_first.month), Decimal("0.00")
    )
    spending = expense + interest_paid
    surplus = income - spending
    rate = savings_rate(income, spending)

    income_categories = _category_breakdown(month_txs, Transaction.Kind.INCOME, income)
    expense_categories = _category_breakdown(month_txs, Transaction.Kind.EXPENSE, expense)

    budget_summary = get_budget_summary(user, month_first)
    budget_rows = []
    for row in budget_summary["rows"]:
        diff = row["limit_amount"] - row["spent"]
        budget_rows.append(
            {
                **row,
                "diff": diff,
                "abs_diff": abs(diff),
                "is_over": diff < Decimal("0.00"),
            }
        )

    transfers = list(
        month_txs.filter(kind=Transaction.Kind.TRANSFER)
        .select_related("loan", "goal", "investment")
        .order_by("date", "id")
    )
    goal_transfers = [t for t in transfers if t.goal_id]
    investment_transfers = [t for t in transfers if t.investment_id]
    loan_transfers = [t for t in transfers if t.loan_id]
    goals_total = sum((t.amount for t in goal_transfers), Decimal("0.00"))
    investments_total = sum((t.amount for t in investment_transfers), Decimal("0.00"))
    loans_total = sum((t.amount for t in loan_transfers), Decimal("0.00"))
    transfers_total = goals_total + investments_total + loans_total

    loans = sorted(
        list_loan_statuses(user),
        key=lambda st: (-st["loan"].annual_rate, st["loan"].name),
    )
    goals = [
        st for st in list_goal_statuses(user, today=today) if st["goal"].is_active
    ]
    net_worth_snapshot = get_net_worth_snapshot(user, today=today)
    has_data = bool(
        income > Decimal("0.00")
        or expense > Decimal("0.00")
        or transfers_total > Decimal("0.00")
        or budget_rows
    )

    return {
        "month": month_first,
        "month_label": month_first.strftime("%B %Y"),
        "generated_on": today,
        "has_data": has_data,
        "income": income,
        "expense": expense,
        "interest_paid": interest_paid,
        "surplus": surplus,
        "savings_rate": rate,
        "income_categories": income_categories,
        "expense_categories": expense_categories,
        "budget_rows": budget_rows,
        "budget_totals": {
            "limit": budget_summary["total_limit"],
            "spent": budget_summary["total_spent"],
            "utilisation": budget_summary["total_utilisation"],
            "diff": budget_summary["total_limit"] - budget_summary["total_spent"],
            "abs_diff": abs(budget_summary["total_limit"] - budget_summary["total_spent"]),
        },
        "transfers": {
            "goals": goal_transfers,
            "investments": investment_transfers,
            "loans": loan_transfers,
            "goals_total": goals_total,
            "investments_total": investments_total,
            "loans_total": loans_total,
            "total": transfers_total,
        },
        "loans": loans,
        "goals": goals,
        "net_worth_snapshot": net_worth_snapshot,
    }


def get_annual_report_data(user, year: int, today: date | None = None) -> dict:
    """Assemble full 12-month annual report data for a given year."""
    today = today or timezone.localdate()
    year_txs = Transaction.objects.filter(user=user, date__year=year)

    monthly_agg = (
        year_txs.filter(kind__in=[Transaction.Kind.INCOME, Transaction.Kind.EXPENSE])
        .annotate(m=TruncMonth("date"))
        .values("m", "kind")
        .annotate(total=Coalesce(Sum("amount"), Decimal("0.00")))
    )
    tx_map: dict[tuple[int, str], Decimal] = {
        (row["m"].month, row["kind"]): row["total"] for row in monthly_agg
    }
    interest_by_m = _loan_interest_by_month(user)

    months = []
    for m_num in range(1, 13):
        m_inc = tx_map.get((m_num, Transaction.Kind.INCOME), Decimal("0.00"))
        m_exp = tx_map.get((m_num, Transaction.Kind.EXPENSE), Decimal("0.00"))
        m_int = interest_by_m.get((year, m_num), Decimal("0.00"))
        m_spend = m_exp + m_int
        m_surp = m_inc - m_spend
        m_rate = savings_rate(m_inc, m_spend)
        months.append(
            {
                "month_num": m_num,
                "month_label": date(year, m_num, 1).strftime("%B"),
                "month_short": date(year, m_num, 1).strftime("%b"),
                "income": m_inc,
                "expense": m_exp,
                "interest_paid": m_int,
                "surplus": m_surp,
                "savings_rate": m_rate,
                "has_activity": (
                    m_inc > Decimal("0.00")
                    or m_exp > Decimal("0.00")
                    or m_int > Decimal("0.00")
                ),
            }
        )

    total_income = sum((r["income"] for r in months), Decimal("0.00"))
    total_expense = sum((r["expense"] for r in months), Decimal("0.00"))
    total_interest = sum((r["interest_paid"] for r in months), Decimal("0.00"))
    total_surplus = sum((r["surplus"] for r in months), Decimal("0.00"))
    annual_rate = savings_rate(total_income, total_expense + total_interest)

    active_income_months = [r for r in months if r["income"] > Decimal("0.00")]
    best_month = (
        max(active_income_months, key=lambda r: (r["savings_rate"], -r["month_num"]))
        if active_income_months
        else None
    )
    worst_month = (
        min(active_income_months, key=lambda r: (r["savings_rate"], r["month_num"]))
        if active_income_months
        else None
    )

    transfer_totals = year_txs.filter(kind=Transaction.Kind.TRANSFER).aggregate(
        goals_total=Coalesce(Sum("amount", filter=Q(goal__isnull=False)), Decimal("0.00")),
        investments_total=Coalesce(
            Sum("amount", filter=Q(investment__isnull=False)), Decimal("0.00")
        ),
        loans_total=Coalesce(Sum("amount", filter=Q(loan__isnull=False)), Decimal("0.00")),
    )
    transfers_total = (
        transfer_totals["goals_total"]
        + transfer_totals["investments_total"]
        + transfer_totals["loans_total"]
    )
    net_worth_snapshot = get_net_worth_snapshot(user, today=today)
    has_data = bool(
        total_income > Decimal("0.00")
        or total_expense > Decimal("0.00")
        or transfers_total > Decimal("0.00")
    )

    return {
        "year": year,
        "generated_on": today,
        "has_data": has_data,
        "months": months,
        "total_income": total_income,
        "total_expense": total_expense,
        "total_interest": total_interest,
        "total_surplus": total_surplus,
        "annual_savings_rate": annual_rate,
        "avg_income": mean_amount([r["income"] for r in months]),
        "avg_expense": mean_amount([r["expense"] for r in months]),
        "avg_surplus": mean_amount([r["surplus"] for r in months]),
        "best_month": best_month,
        "worst_month": worst_month,
        "income_categories": _category_breakdown(year_txs, Transaction.Kind.INCOME, total_income),
        "expense_categories": _category_breakdown(
            year_txs, Transaction.Kind.EXPENSE, total_expense
        ),
        "transfers": {
            **transfer_totals,
            "total": transfers_total,
        },
        "net_worth_snapshot": net_worth_snapshot,
    }
