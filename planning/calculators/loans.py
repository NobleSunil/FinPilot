"""Pure-Python loan & debt repayment calculators.

Conventions:
- Monthly compounding using monthly rate = (annual_rate_pct / 100) / 12.
- All payments occur at the END of each month after monthly interest accrues.
- Monetary values are Decimal rounded with ROUND_HALF_UP to 2 decimal places.
"""

from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

TWO_PLACES = Decimal("0.01")
HUNDRED = Decimal("100")
TWELVE = Decimal("12")
ZERO = Decimal("0.00")


def _to_decimal(value: Decimal | int | str) -> Decimal:
    return value if isinstance(value, Decimal) else Decimal(str(value))


def _round(value: Decimal) -> Decimal:
    return value.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def emi(
    principal: Decimal | int | str,
    annual_rate_pct: Decimal | int | str,
    months: int,
) -> Decimal:
    """Compute fixed monthly EMI (monthly compounding, end-of-month payment)."""
    if months <= 0:
        raise ValueError("months must be positive.")
    p = _to_decimal(principal)
    if p <= ZERO:
        return ZERO
    r = (_to_decimal(annual_rate_pct) / HUNDRED) / TWELVE
    if r == ZERO:
        return _round(p / Decimal(months))
    factor = (Decimal("1") + r) ** months
    return _round((p * r * factor) / (factor - Decimal("1")))


def amortisation_schedule(
    balance: Decimal | int | str,
    annual_rate_pct: Decimal | int | str,
    emi_amount: Decimal | int | str,
    extra_monthly: Decimal | int | str = 0,
    lump_sum: Decimal | int | str = 0,
    lump_month: int | None = None,
    max_months: int = 600,
) -> dict:
    """Build month-by-month amortisation schedule (end-of-month payments).

    Returns {"rows": [...], "summary": {"months", "total_interest", "paid_off"}}.
    Stops early with paid_off=False if payment cannot cover monthly interest.
    """
    bal = _round(_to_decimal(balance))
    if bal <= ZERO:
        return {
            "rows": [],
            "summary": {"months": 0, "total_interest": ZERO, "paid_off": True},
        }

    r = (_to_decimal(annual_rate_pct) / HUNDRED) / TWELVE
    base_emi = _to_decimal(emi_amount)
    extra = _to_decimal(extra_monthly)
    lump = _to_decimal(lump_sum)

    rows = []
    total_interest = ZERO
    paid_off = False

    for month in range(1, max_months + 1):
        interest = _round(bal * r)
        has_future_lump = lump > ZERO and lump_month is not None and month <= lump_month
        if extra <= ZERO and not has_future_lump and base_emi <= interest:
            break

        lump_this_month = lump if (lump_month is not None and month == lump_month) else ZERO
        planned = _round(base_emi + extra + lump_this_month)
        due = bal + interest

        if planned >= due:
            payment = due
            principal_paid = bal
            bal = ZERO
        else:
            payment = planned
            principal_paid = payment - interest
            bal = bal - principal_paid

        total_interest += interest
        rows.append(
            {
                "month": month,
                "interest": interest,
                "principal": principal_paid,
                "payment": payment,
                "balance": bal,
            }
        )
        if bal <= ZERO:
            paid_off = True
            break

    return {
        "rows": rows,
        "summary": {
            "months": len(rows),
            "total_interest": _round(total_interest),
            "paid_off": paid_off,
        },
    }


def prepayment_effect(
    balance: Decimal | int | str,
    annual_rate_pct: Decimal | int | str,
    emi_amount: Decimal | int | str,
    extra_monthly: Decimal | int | str = 0,
    lump_sum: Decimal | int | str = 0,
    lump_month: int | None = None,
    max_months: int = 600,
) -> dict:
    """Compare baseline schedule against prepayment (months_saved, interest_saved)."""
    base = amortisation_schedule(
        balance, annual_rate_pct, emi_amount, max_months=max_months
    )["summary"]
    with_pre = amortisation_schedule(
        balance,
        annual_rate_pct,
        emi_amount,
        extra_monthly=extra_monthly,
        lump_sum=lump_sum,
        lump_month=lump_month,
        max_months=max_months,
    )["summary"]
    return {
        "months_saved": base["months"] - with_pre["months"],
        "interest_saved": _round(base["total_interest"] - with_pre["total_interest"]),
        "base": base,
        "with_prepayment": with_pre,
    }


@dataclass
class _SimLoan:
    loan_id: int
    name: str
    balance: Decimal
    rate_pct: Decimal
    monthly_rate: Decimal
    min_emi: Decimal


def simulate_strategy(
    loans: list[tuple[int, str, Decimal | int | str, Decimal | int | str, Decimal | int | str]],
    monthly_budget: Decimal | int | str,
    strategy: str,
    max_months: int = 600,
) -> dict:
    """Simulate multi-loan payoff using 'snowball' or 'avalanche' strategy.

    loans: list of (id, name, balance, annual_rate_pct, emi).
    Freed EMIs automatically roll over because total monthly_budget stays fixed.
    """
    if strategy not in {"snowball", "avalanche"}:
        raise ValueError(f"Unsupported strategy: {strategy}")

    budget = _round(_to_decimal(monthly_budget))
    sim_loans = [
        _SimLoan(
            loan_id=lid,
            name=name,
            balance=_round(_to_decimal(bal)),
            rate_pct=_to_decimal(rate_pct),
            monthly_rate=(_to_decimal(rate_pct) / HUNDRED) / TWELVE,
            min_emi=_round(_to_decimal(min_emi)),
        )
        for lid, name, bal, rate_pct, min_emi in loans
        if _round(_to_decimal(bal)) > ZERO
    ]

    if not sim_loans:
        return {
            "months": 0,
            "total_interest": ZERO,
            "payoff_order": [],
            "payoff_months": {},
            "paid_off": True,
        }

    min_emi_sum = sum((ln.min_emi for ln in sim_loans), ZERO)
    if budget < min_emi_sum:
        raise ValueError("monthly_budget cannot be less than the sum of minimum EMIs.")

    total_interest = ZERO
    payoff_order: list[str] = []
    payoff_months: dict[int, int] = {}
    months = 0
    paid_off = False

    for month in range(1, max_months + 1):
        active = [ln for ln in sim_loans if ln.balance > ZERO]
        if not active:
            paid_off = True
            break

        months = month
        start_total_bal = sum((ln.balance for ln in active), ZERO)
        remaining_budget = budget

        # 1. Accrue monthly interest and pay each loan's minimum EMI (capped at due)
        for ln in active:
            interest = _round(ln.balance * ln.monthly_rate)
            total_interest += interest
            due = ln.balance + interest
            min_pay = min(due, ln.min_emi, remaining_budget)
            ln.balance = due - min_pay
            remaining_budget -= min_pay
            if ln.balance <= ZERO:
                ln.balance = ZERO
                if ln.loan_id not in payoff_months:
                    payoff_months[ln.loan_id] = month
                    payoff_order.append(ln.name)

        # 2. Apply leftover budget to target loan(s) in strategy priority order
        while remaining_budget > ZERO:
            still_active = [ln for ln in sim_loans if ln.balance > ZERO]
            if not still_active:
                break
            if strategy == "snowball":
                still_active.sort(key=lambda ln: (ln.balance, ln.loan_id))
            else:
                still_active.sort(key=lambda ln: (-ln.rate_pct, ln.loan_id))

            target = still_active[0]
            extra_pay = min(remaining_budget, target.balance)
            target.balance -= extra_pay
            remaining_budget -= extra_pay
            if target.balance <= ZERO:
                target.balance = ZERO
                if target.loan_id not in payoff_months:
                    payoff_months[target.loan_id] = month
                    payoff_order.append(target.name)

        end_total_bal = sum((ln.balance for ln in sim_loans if ln.balance > ZERO), ZERO)
        if end_total_bal <= ZERO:
            paid_off = True
            break
        if end_total_bal >= start_total_bal:
            paid_off = False
            break

    return {
        "months": months,
        "total_interest": _round(total_interest),
        "payoff_order": payoff_order,
        "payoff_months": payoff_months,
        "paid_off": paid_off,
    }


def apply_repayments(
    opening_outstanding: Decimal | int | str,
    annual_rate_pct: Decimal | int | str,
    repayments: list[tuple[date, Decimal | int | str]],
) -> dict:
    """Apply chronological repayments against an opening loan balance.

    Each repayment first covers one month's interest = outstanding * rate/12,
    then reduces principal (never below 0). Assumes one repayment per month.
    """
    outstanding = _round(_to_decimal(opening_outstanding))
    r = (_to_decimal(annual_rate_pct) / HUNDRED) / TWELVE
    interest_paid = ZERO
    principal_paid = ZERO
    history: list[dict] = []

    for rep_date, raw_amount in sorted(repayments, key=lambda item: item[0]):
        if outstanding <= ZERO:
            break
        amount = _round(_to_decimal(raw_amount))
        if amount <= ZERO:
            continue
        interest = _round(outstanding * r)
        if amount <= interest:
            int_part = amount
            prin_part = ZERO
        else:
            int_part = interest
            prin_part = min(outstanding, amount - interest)
        outstanding = _round(outstanding - prin_part)
        interest_paid += int_part
        principal_paid += prin_part
        history.append(
            {
                "date": rep_date,
                "amount": amount,
                "interest": int_part,
                "principal": prin_part,
                "outstanding": outstanding,
            }
        )

    return {
        "outstanding": _round(outstanding),
        "interest_paid": _round(interest_paid),
        "principal_paid": _round(principal_paid),
        "history": history,
    }
