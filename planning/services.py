from collections import defaultdict
from datetime import date
from decimal import Decimal

from django.db.models import Q, Sum
from django.db.models.functions import Coalesce, TruncMonth
from django.utils import timezone

from accounts.models import FinancialProfile
from finance.models import Goal, Investment, Loan, RecurringItem, Transaction
from finance.services import (
    avg_monthly_essential,
    avg_monthly_surplus,
    get_budget_summary,
    get_dashboard_summary,
    goal_status,
    loan_status,
)
from planning.calculators.allocation import (
    AllocationConfig,
    AllocationInput,
    GoalInput,
    LoanInput,
    allocate,
)
from planning.calculators.basic import mean_amount, monthly_equivalent
from planning.calculators.goals import emergency_target
from planning.models import AllocationPlan

ZERO = Decimal("0.00")


def goal_feasibility(req_monthly: Decimal | None, avg_surplus: Decimal) -> str | None:
    """Return illustrative goal pace label against 3-month average surplus."""
    if req_monthly is None:
        return None
    if req_monthly <= ZERO:
        return "On track"
    if avg_surplus <= ZERO or req_monthly > avg_surplus * Decimal("2"):
        return "Unrealistic"
    if req_monthly > avg_surplus:
        return "Stretch"
    return "On track"


def _recent_monthly_income_fallback(user) -> Decimal:
    monthly_rows = list(
        Transaction.objects.filter(user=user, kind=Transaction.Kind.INCOME)
        .annotate(m=TruncMonth("date"))
        .values("m")
        .annotate(total=Coalesce(Sum("amount"), ZERO))
        .order_by("-m")[:3]
    )
    return mean_amount([row["total"] for row in monthly_rows])


def _recent_monthly_expense_avg(user) -> Decimal:
    monthly_rows = list(
        Transaction.objects.filter(user=user, kind=Transaction.Kind.EXPENSE)
        .annotate(m=TruncMonth("date"))
        .values("m")
        .annotate(total=Coalesce(Sum("amount"), ZERO))
        .order_by("-m")[:3]
    )
    if monthly_rows:
        return mean_amount([row["total"] for row in monthly_rows])
    return avg_monthly_essential(user)


def allocation_inputs(user, today: date | None = None) -> AllocationInput:
    """Assemble pure AllocationInput from user's recurring, essential, debt, and goal state."""
    today = today or timezone.localdate()
    profile, _ = FinancialProfile.objects.get_or_create(user=user)

    active_income_items = RecurringItem.objects.filter(
        user=user, kind=RecurringItem.Kind.INCOME, is_active=True
    )
    income = sum(
        (monthly_equivalent(item.amount, item.frequency) for item in active_income_items),
        ZERO,
    )
    if income <= ZERO:
        income = _recent_monthly_income_fallback(user)

    essentials = avg_monthly_essential(user)

    nonessential_items = RecurringItem.objects.filter(
        user=user,
        kind=RecurringItem.Kind.EXPENSE,
        is_active=True,
        category__is_essential=False,
    )
    nonessential_recurring = sum(
        (monthly_equivalent(item.amount, item.frequency) for item in nonessential_items),
        ZERO,
    )

    loan_inputs: list[LoanInput] = []
    for loan in Loan.objects.filter(user=user):
        st = loan_status(loan)
        if st["outstanding"] > ZERO:
            loan_inputs.append(
                LoanInput(
                    id=loan.id,
                    name=loan.name,
                    emi=loan.emi_amount,
                    annual_rate_pct=loan.annual_rate,
                    outstanding=st["outstanding"],
                )
            )

    emg_goal = Goal.objects.filter(
        user=user, goal_type=Goal.GoalType.EMERGENCY, is_active=True
    ).first()
    if emg_goal:
        emg_saved = goal_status(emg_goal, today=today)["saved"]
        emg_target = emg_goal.target_amount
    else:
        emg_saved = ZERO
        emg_target = emergency_target(essentials, profile.emergency_months)

    goal_inputs: list[GoalInput] = []
    other_goals = Goal.objects.filter(user=user, is_active=True).exclude(
        goal_type=Goal.GoalType.EMERGENCY
    )
    for goal in other_goals:
        gst = goal_status(goal, today=today)
        remaining = max(ZERO, goal.target_amount - gst["saved"])
        req_monthly = gst["required_monthly"] if gst["required_monthly"] is not None else ZERO
        if remaining > ZERO:
            goal_inputs.append(
                GoalInput(
                    id=goal.id,
                    name=goal.name,
                    priority=goal.priority,
                    remaining=remaining,
                    required_monthly=req_monthly,
                )
            )

    config = AllocationConfig(
        high_interest_threshold_pct=profile.high_interest_threshold_pct,
        wants_pct=profile.wants_pct,
        debt_share_pct=profile.debt_share_pct,
    )

    return AllocationInput(
        income=income,
        essentials=essentials,
        loans=tuple(loan_inputs),
        nonessential_recurring=nonessential_recurring,
        emergency_saved=emg_saved,
        emergency_target=emg_target,
        min_emergency_months=1,
        goals=tuple(goal_inputs),
        risk_level=profile.risk_level,
        config=config,
    )


def build_snapshot(user, today: date | None = None) -> dict:
    """Build aggregated user financial snapshot for pure-Python insight rules."""
    today = today or timezone.localdate()
    month_first = today.replace(day=1)
    profile, _ = FinancialProfile.objects.get_or_create(user=user)
    dash = get_dashboard_summary(user, today=today)
    budget_summary = get_budget_summary(user, month_first)
    avg_essential = avg_monthly_essential(user)
    avg_surplus = avg_monthly_surplus(user)

    tx_count_month = Transaction.objects.filter(
        user=user, date__year=today.year, date__month=today.month
    ).count()

    prior_exp_rows = list(
        Transaction.objects.filter(
            user=user,
            kind=Transaction.Kind.EXPENSE,
            date__lt=month_first,
        )
        .annotate(m=TruncMonth("date"))
        .values("m")
        .annotate(total=Coalesce(Sum("amount"), ZERO))
        .order_by("-m")[:3]
    )
    prior_3m_avg_expense = mean_amount([row["total"] for row in prior_exp_rows])

    top_increasing_category = None
    if prior_exp_rows and dash["expense"] > prior_3m_avg_expense:
        prior_months = [row["m"] for row in prior_exp_rows]
        curr_cat_totals = {
            r["category__name"]: r["total"]
            for r in Transaction.objects.filter(
                user=user,
                kind=Transaction.Kind.EXPENSE,
                date__year=today.year,
                date__month=today.month,
                category__isnull=False,
            )
            .values("category__name")
            .annotate(total=Coalesce(Sum("amount"), ZERO))
        }
        prior_cat_sums: dict[str, Decimal] = defaultdict(lambda: ZERO)
        for r in (
            Transaction.objects.filter(
                user=user,
                kind=Transaction.Kind.EXPENSE,
                date__lt=month_first,
                category__isnull=False,
            )
            .annotate(m=TruncMonth("date"))
            .filter(m__in=prior_months)
            .values("category__name")
            .annotate(total=Coalesce(Sum("amount"), ZERO))
        ):
            prior_cat_sums[r["category__name"]] = r["total"]

        n_prior = Decimal(len(prior_months))
        best_delta = ZERO
        for cat_name, curr_val in curr_cat_totals.items():
            delta = curr_val - (prior_cat_sums[cat_name] / n_prior)
            if delta > best_delta:
                best_delta = delta
                top_increasing_category = cat_name

    loan_rows = []
    for loan in Loan.objects.filter(user=user):
        lst = loan_status(loan)
        loan_rows.append(
            {
                "name": loan.name,
                "outstanding": lst["outstanding"],
                "annual_rate": loan.annual_rate,
                "emi": loan.emi_amount,
            }
        )

    goal_rows = []
    for goal in Goal.objects.filter(user=user, is_active=True).exclude(
        goal_type=Goal.GoalType.EMERGENCY
    ):
        gst = goal_status(goal, today=today)
        goal_rows.append(
            {
                "name": goal.name,
                "feasibility": goal_feasibility(gst["required_monthly"], avg_surplus),
            }
        )

    has_emergency_goal = Goal.objects.filter(
        user=user, goal_type=Goal.GoalType.EMERGENCY, is_active=True
    ).exists()

    nonessential_items = RecurringItem.objects.filter(
        user=user,
        kind=RecurringItem.Kind.EXPENSE,
        is_active=True,
        category__is_essential=False,
    )
    nonessential_with_eq = sorted(
        [
            (item.name, monthly_equivalent(item.amount, item.frequency))
            for item in nonessential_items
        ],
        key=lambda x: -x[1],
    )
    nonessential_monthly = sum((eq for _, eq in nonessential_with_eq), ZERO)

    return {
        "month_income": dash["income"],
        "month_expense": dash["expense"],
        "month_loan_interest": dash["loan_interest_paid"],
        "tx_count_month": tx_count_month,
        "budgets": [
            {"name": r["category"].name, "utilisation": r["utilisation"]}
            for r in budget_summary["rows"]
        ],
        "prior_3m_avg_expense": prior_3m_avg_expense,
        "top_increasing_category": top_increasing_category,
        "loans": loan_rows,
        "high_interest_threshold_pct": profile.high_interest_threshold_pct,
        "avg_monthly_essential": avg_essential,
        "emergency_coverage_months": dash["emergency_coverage"],
        "emergency_target_months": profile.emergency_months,
        "has_emergency_goal": has_emergency_goal,
        "goals": goal_rows,
        "nonessential_recurring_monthly": nonessential_monthly,
        "top_nonessential_recurring": [name for name, _ in nonessential_with_eq[:3]],
        "investment_count": Investment.objects.filter(user=user).count(),
    }


def _group_plan_lines(lines: list[dict]) -> dict[str, Decimal]:
    grouped = {
        "emergency": ZERO,
        "debt": ZERO,
        "goals": ZERO,
        "investments": ZERO,
    }
    for ln in lines:
        key = ln.get("key", "")
        amt = Decimal(str(ln.get("amount", "0.00")))
        if key in {"emergency_min", "emergency_full"}:
            grouped["emergency"] += amt
        elif key in {"mandatory_emis", "debt_extra"}:
            grouped["debt"] += amt
        elif key.startswith("goal_"):
            grouped["goals"] += amt
        elif key.startswith("invest_"):
            grouped["investments"] += amt
    return grouped


def actual_vs_plan(user, month: date) -> dict:
    """Compare this month's actual transfers against saved (or live) plan buckets."""
    month_first = month.replace(day=1)
    saved_plan = AllocationPlan.objects.filter(user=user, month=month_first).first()

    if saved_plan:
        plan_lines = saved_plan.lines
        source = "saved"
    else:
        live_res = allocate(allocation_inputs(user, today=month_first))
        plan_lines = [
            {
                "key": ln.key,
                "label": ln.label,
                "amount": str(ln.amount),
                "reason": ln.reason,
            }
            for ln in live_res.lines
        ]
        source = "live"

    planned = _group_plan_lines(plan_lines)

    actual_agg = Transaction.objects.filter(
        user=user,
        kind=Transaction.Kind.TRANSFER,
        date__year=month_first.year,
        date__month=month_first.month,
    ).aggregate(
        emergency=Coalesce(
            Sum("amount", filter=Q(goal__goal_type=Goal.GoalType.EMERGENCY)),
            ZERO,
        ),
        debt=Coalesce(Sum("amount", filter=Q(loan__isnull=False)), ZERO),
        goals=Coalesce(
            Sum(
                "amount",
                filter=Q(goal__isnull=False) & ~Q(goal__goal_type=Goal.GoalType.EMERGENCY),
            ),
            ZERO,
        ),
        investments=Coalesce(Sum("amount", filter=Q(investment__isnull=False)), ZERO),
    )

    buckets = [
        ("Emergency Fund", "emergency"),
        ("Debt Repayments", "debt"),
        ("Goals & Savings", "goals"),
        ("Investments", "investments"),
    ]
    rows = []
    for label, key in buckets:
        p_amt = planned[key]
        a_amt = actual_agg[key]
        rows.append(
            {
                "label": label,
                "planned": p_amt,
                "actual": a_amt,
                "diff": a_amt - p_amt,
            }
        )

    return {"source": source, "saved_plan": saved_plan, "rows": rows}


def forecast_defaults(user) -> dict:
    """Return prefilled forecast & retirement defaults from user's profile and history."""
    profile, _ = FinancialProfile.objects.get_or_create(user=user)
    dash = get_dashboard_summary(user)
    alloc_in = allocation_inputs(user)
    monthly_expense = _recent_monthly_expense_avg(user)

    inv_months = list(
        Transaction.objects.filter(
            user=user,
            kind=Transaction.Kind.TRANSFER,
            investment__isnull=False,
        )
        .annotate(m=TruncMonth("date"))
        .values("m")
        .annotate(total=Coalesce(Sum("amount"), ZERO))
        .order_by("-m")[:3]
    )
    avg_inv_contrib = mean_amount([row["total"] for row in inv_months])

    return {
        "start_net_worth": dash["net_worth"],
        "monthly_income": alloc_in.income,
        "monthly_expense": monthly_expense,
        "salary_growth_pct": profile.salary_growth_pct,
        "expense_growth_pct": profile.expense_growth_pct,
        "expected_return_pct": profile.expected_return_pct,
        "post_retirement_return_pct": profile.post_retirement_return_pct,
        "inflation_pct": profile.inflation_pct,
        "current_age": profile.current_age,
        "retirement_age": profile.retirement_age,
        "retirement_years": profile.retirement_years,
        "existing_investment_value": dash["total_investment_value"],
        "avg_investment_contribution": avg_inv_contrib,
    }
