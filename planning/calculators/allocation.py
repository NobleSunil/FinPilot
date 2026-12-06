"""Pure-Python deterministic salary allocation waterfall calculator.

All monetary values are Decimal rounded with ROUND_HALF_UP to 2 decimal places.
"""

from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from typing import Sequence

from planning.investment_info import ALLOCATION_BY_RISK, INVESTMENT_GUIDE

TWO_PLACES = Decimal("0.01")
HUNDRED = Decimal("100")
ZERO = Decimal("0.00")


def _to_decimal(value: Decimal | int | str) -> Decimal:
    return value if isinstance(value, Decimal) else Decimal(str(value))


def _round(value: Decimal) -> Decimal:
    return value.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class AllocationConfig:
    high_interest_threshold_pct: Decimal = Decimal("12.00")
    wants_pct: Decimal = Decimal("20.00")
    debt_share_pct: Decimal = Decimal("60.00")
    emergency_spread_months: int = 6
    min_emergency_spread_months: int = 3


@dataclass(frozen=True)
class LoanInput:
    id: int
    name: str
    emi: Decimal
    annual_rate_pct: Decimal
    outstanding: Decimal


@dataclass(frozen=True)
class GoalInput:
    id: int
    name: str
    priority: int
    remaining: Decimal
    required_monthly: Decimal


@dataclass(frozen=True)
class AllocationInput:
    income: Decimal
    essentials: Decimal
    loans: Sequence[LoanInput | tuple] = ()
    nonessential_recurring: Decimal = ZERO
    emergency_saved: Decimal = ZERO
    emergency_target: Decimal = ZERO
    min_emergency_months: int = 1
    goals: Sequence[GoalInput | tuple] = ()
    risk_level: str = "moderate"
    config: AllocationConfig = field(default_factory=AllocationConfig)


@dataclass(frozen=True)
class AllocationLine:
    key: str
    label: str
    amount: Decimal
    reason: str


@dataclass(frozen=True)
class AllocationResult:
    lines: tuple[AllocationLine, ...]
    is_deficit: bool
    shortfall: Decimal
    unallocated: Decimal
    warnings: tuple[str, ...]


def _normalize_loan(item: LoanInput | tuple) -> LoanInput:
    if isinstance(item, LoanInput):
        return item
    lid, name, emi_val, rate_val, out_val = item
    return LoanInput(
        id=int(lid),
        name=str(name),
        emi=_round(max(ZERO, _to_decimal(emi_val))),
        annual_rate_pct=_round(max(ZERO, _to_decimal(rate_val))),
        outstanding=_round(max(ZERO, _to_decimal(out_val))),
    )


def _normalize_goal(item: GoalInput | tuple) -> GoalInput:
    if isinstance(item, GoalInput):
        return item
    gid, name, prio, rem_val, req_val = item
    return GoalInput(
        id=int(gid),
        name=str(name),
        priority=int(prio),
        remaining=_round(max(ZERO, _to_decimal(rem_val))),
        required_monthly=_round(max(ZERO, _to_decimal(req_val))),
    )


def allocate(inputs: AllocationInput) -> AllocationResult:
    """Run the 8-step salary allocation waterfall deterministically."""
    cfg = inputs.config
    income = _round(max(ZERO, _to_decimal(inputs.income)))
    essentials = _round(max(ZERO, _to_decimal(inputs.essentials)))
    nonessential_rec = _round(max(ZERO, _to_decimal(inputs.nonessential_recurring)))
    emg_saved = _round(max(ZERO, _to_decimal(inputs.emergency_saved)))
    emg_target = _round(max(ZERO, _to_decimal(inputs.emergency_target)))

    loans = [_normalize_loan(ln) for ln in inputs.loans]
    active_loans = [ln for ln in loans if ln.outstanding > ZERO]
    mandatory_emis = _round(sum((ln.emi for ln in active_loans), ZERO))

    lines: list[AllocationLine] = []
    warnings: list[str] = []
    committed = essentials + mandatory_emis

    if income < committed:
        shortfall = _round(committed - income)
        available = income
        ess_alloc = min(available, essentials)
        available -= ess_alloc
        emi_alloc = min(available, mandatory_emis)
        lines.append(
            AllocationLine(
                key="essentials",
                label="Essential Expenses",
                amount=ess_alloc,
                reason=f"Essential living needs require ₹{essentials:,.2f}/mo.",
            )
        )
        lines.append(
            AllocationLine(
                key="mandatory_emis",
                label="Mandatory Loan EMIs",
                amount=emi_alloc,
                reason=f"Combined loan EMIs require ₹{mandatory_emis:,.2f}/mo.",
            )
        )
        warnings.append(
            f"Monthly deficit of ₹{shortfall:,.2f}: income (₹{income:,.2f}) does not cover "
            f"essentials and EMIs (₹{committed:,.2f})."
        )
        unallocated = _round(income - sum((ln.amount for ln in lines), ZERO))
        return AllocationResult(
            lines=tuple(lines),
            is_deficit=True,
            shortfall=shortfall,
            unallocated=unallocated,
            warnings=tuple(warnings),
        )

    available = income

    # 1. Essentials
    available -= essentials
    lines.append(
        AllocationLine(
            key="essentials",
            label="Essential Expenses",
            amount=essentials,
            reason=f"Covers average essential monthly needs of ₹{essentials:,.2f}.",
        )
    )

    # 2. Mandatory EMIs
    available -= mandatory_emis
    lines.append(
        AllocationLine(
            key="mandatory_emis",
            label="Mandatory Loan EMIs",
            amount=mandatory_emis,
            reason=f"Covers required minimum EMIs across {len(active_loans)} active loan(s).",
        )
    )

    # 3. Wants reserve
    wants_pct_amt = _round(income * (_to_decimal(cfg.wants_pct) / HUNDRED))
    wants_needed = max(wants_pct_amt, nonessential_rec)
    wants_amt = min(available, wants_needed)
    available -= wants_amt
    lines.append(
        AllocationLine(
            key="wants",
            label="Wants & Lifestyle Reserve",
            amount=wants_amt,
            reason=(
                f"Reserves max({cfg.wants_pct}% of income = ₹{wants_pct_amt:,.2f}, "
                f"non-essential bills = ₹{nonessential_rec:,.2f})."
            ),
        )
    )

    # 4. Emergency minimum
    min_emg_target = _round(Decimal(inputs.min_emergency_months) * essentials)
    gap_min = max(ZERO, min_emg_target - emg_saved)
    step4_needed = _round(gap_min / Decimal(max(1, cfg.min_emergency_spread_months)))
    step4_amt = min(available, step4_needed)
    available -= step4_amt
    emg_after_step4 = emg_saved + step4_amt
    if step4_amt > ZERO:
        lines.append(
            AllocationLine(
                key="emergency_min",
                label="Emergency Buffer (Minimum)",
                amount=step4_amt,
                reason=(
                    f"Closes minimum {inputs.min_emergency_months}-month emergency gap "
                    f"(₹{gap_min:,.2f}) over {cfg.min_emergency_spread_months} months."
                ),
            )
        )

    # 5. High-interest debt extra
    threshold = _to_decimal(cfg.high_interest_threshold_pct)
    hi_loans = sorted(
        [ln for ln in active_loans if ln.annual_rate_pct >= threshold],
        key=lambda ln: (-ln.annual_rate_pct, ln.id),
    )
    total_hi_outstanding = _round(sum((ln.outstanding for ln in hi_loans), ZERO))
    debt_extra_amt = ZERO
    if hi_loans and available > ZERO:
        debt_cap = _round(available * (_to_decimal(cfg.debt_share_pct) / HUNDRED))
        debt_extra_amt = min(debt_cap, total_hi_outstanding, available)
        available -= debt_extra_amt
        top_loan = hi_loans[0]
        if debt_extra_amt > ZERO:
            lines.append(
                AllocationLine(
                    key="debt_extra",
                    label=f"Extra Debt Prepayment ({top_loan.name})",
                    amount=debt_extra_amt,
                    reason=(
                        f"Directs {cfg.debt_share_pct}% of remaining cash toward "
                        f"{top_loan.name} ({top_loan.annual_rate_pct}% p.a. >= "
                        f"{threshold}% threshold)."
                    ),
                )
            )

    # 6. Emergency to full target
    gap_full = max(ZERO, emg_target - emg_after_step4)
    step6_needed = _round(gap_full / Decimal(max(1, cfg.emergency_spread_months)))
    step6_amt = min(available, step6_needed)
    available -= step6_amt
    emg_after_step6 = emg_after_step4 + step6_amt
    if step6_amt > ZERO:
        lines.append(
            AllocationLine(
                key="emergency_full",
                label="Emergency Fund (Full Target)",
                amount=step6_amt,
                reason=(
                    f"Builds remaining emergency gap (₹{gap_full:,.2f}) toward "
                    f"₹{emg_target:,.2f} target over {cfg.emergency_spread_months} months."
                ),
            )
        )

    # 7. Goals by priority (1 first, then larger required_monthly first)
    goals = sorted(
        [_normalize_goal(g) for g in inputs.goals],
        key=lambda g: (g.priority, -g.required_monthly, g.id),
    )
    for goal in goals:
        if available <= ZERO:
            break
        if goal.remaining <= ZERO or goal.required_monthly <= ZERO:
            continue
        goal_amt = min(available, goal.required_monthly, goal.remaining)
        if goal_amt > ZERO:
            available -= goal_amt
            lines.append(
                AllocationLine(
                    key=f"goal_{goal.id}",
                    label=f"Goal: {goal.name}",
                    amount=goal_amt,
                    reason=(
                        f"Priority {goal.priority} goal needing ₹{goal.required_monthly:,.2f}/mo "
                        f"(₹{goal.remaining:,.2f} left)."
                    ),
                )
            )

    # 8. Investments (only if min emergency met AND no high-interest debt remains outstanding)
    emergency_ready = emg_after_step6 >= min_emg_target
    hi_debt_remaining = (total_hi_outstanding - debt_extra_amt) > ZERO
    if emergency_ready and not hi_debt_remaining:
        risk = inputs.risk_level if inputs.risk_level in ALLOCATION_BY_RISK else "moderate"
        splits = ALLOCATION_BY_RISK[risk]
        invest_pool = available
        invested_running = ZERO
        for code, pct in splits.items():
            amt = _round(invest_pool * (Decimal(pct) / HUNDRED))
            if invested_running + amt > invest_pool:
                amt = invest_pool - invested_running
            if amt > ZERO:
                invested_running += amt
                label = INVESTMENT_GUIDE.get(code, {}).get("label", code)
                lines.append(
                    AllocationLine(
                        key=f"invest_{code.lower()}",
                        label=f"Invest: {label}",
                        amount=amt,
                        reason=(
                            f"{pct}% of ₹{invest_pool:,.2f} investable surplus under "
                            f"{risk} risk profile."
                        ),
                    )
                )
        available -= invested_running
    else:
        block_reasons = []
        if not emergency_ready:
            block_reasons.append(
                f"emergency savings (₹{emg_after_step6:,.2f}) below 1-month minimum "
                f"(₹{min_emg_target:,.2f})"
            )
        if hi_debt_remaining:
            block_reasons.append(
                f"high-interest debt (₹{total_hi_outstanding - debt_extra_amt:,.2f}) "
                f"still outstanding"
            )
        lines.append(
            AllocationLine(
                key="investments_blocked",
                label="Investments (Paused)",
                amount=ZERO,
                reason=f"Blocked because {' and '.join(block_reasons)}.",
            )
        )

    unallocated = _round(income - sum((ln.amount for ln in lines), ZERO))
    if unallocated < ZERO:
        unallocated = ZERO

    return AllocationResult(
        lines=tuple(lines),
        is_deficit=False,
        shortfall=ZERO,
        unallocated=unallocated,
        warnings=tuple(warnings),
    )
