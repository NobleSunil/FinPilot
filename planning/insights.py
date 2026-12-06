"""Pure-Python financial insights rule engine (R1-R11).

All rules evaluate an aggregated snapshot dict with Decimal math and zero Django imports.
"""

from dataclasses import dataclass
from decimal import Decimal

DEFAULTS = {
    "high_interest_threshold_pct": Decimal("12.00"),
    "high_interest_severe_pct": Decimal("18.00"),
    "savings_rate_low_pct": Decimal("10.00"),
    "savings_rate_good_pct": Decimal("20.00"),
    "budget_warn_pct": Decimal("80.00"),
    "budget_over_pct": Decimal("100.00"),
    "expense_spike_pct": Decimal("15.00"),
    "emi_income_medium_pct": Decimal("30.00"),
    "emi_income_high_pct": Decimal("40.00"),
    "emergency_low_months": Decimal("3.00"),
    "nonessential_recurring_pct": Decimal("10.00"),
}

SEVERITY_RANK = {"high": 0, "medium": 1, "low": 2, "positive": 3}
ZERO = Decimal("0.00")
HUNDRED = Decimal("100")


@dataclass(frozen=True)
class Insight:
    rule_id: str
    severity: str
    title: str
    message: str
    why: str
    action: str


def _d(val) -> Decimal:
    if val is None:
        return ZERO
    return val if isinstance(val, Decimal) else Decimal(str(val))


def generate_insights(snapshot: dict, thresholds: dict | None = None) -> list[Insight]:
    """Evaluate R1-R11 against a user's monthly snapshot and return sorted insights."""
    cfg = {**DEFAULTS, **(thresholds or {})}
    insights: list[Insight] = []

    income = _d(snapshot.get("month_income"))
    expense = _d(snapshot.get("month_expense"))
    loan_interest = _d(snapshot.get("month_loan_interest"))
    spending = expense + loan_interest
    tx_count_month = int(snapshot.get("tx_count_month", 0) or 0)

    # R1: Monthly deficit
    if spending > income and (income > ZERO or spending > ZERO):
        deficit = spending - income
        insights.append(
            Insight(
                rule_id="R1",
                severity="high",
                title="Monthly Cashflow Deficit",
                message=(
                    f"Spending plus loan interest (₹{spending:,.2f}) exceeded income "
                    f"(₹{income:,.2f}) by ₹{deficit:,.2f} this month."
                ),
                why="Fired because current-month expenses + loan interest > current-month income.",
                action="Review discretionary categories or pause non-essential outflows.",
            )
        )

    # R2: Savings rate
    if income > ZERO:
        sr = ((income - spending) / income) * HUNDRED
        if sr < ZERO:
            insights.append(
                Insight(
                    rule_id="R2",
                    severity="high",
                    title="Negative Savings Rate",
                    message=f"Your savings rate is {sr:.2f}% this month.",
                    why="Fired because savings rate fell below 0%.",
                    action="Trim variable expenses so spending stays under monthly income.",
                )
            )
        elif sr < cfg["savings_rate_low_pct"]:
            insights.append(
                Insight(
                    rule_id="R2",
                    severity="medium",
                    title="Low Savings Rate",
                    message=(
                        f"Your savings rate is {sr:.2f}%, below the "
                        f"{cfg['savings_rate_low_pct']}% benchmark."
                    ),
                    why=f"Fired because savings rate ({sr:.2f}%) is between 0% and 10%.",
                    action="Check Salary Allocation to identify room for higher monthly savings.",
                )
            )
        elif sr >= cfg["savings_rate_good_pct"]:
            insights.append(
                Insight(
                    rule_id="R2",
                    severity="positive",
                    title="Strong Savings Rate",
                    message=f"You saved {sr:.2f}% of your income this month.",
                    why=(
                        f"Fired because savings rate is at or above "
                        f"{cfg['savings_rate_good_pct']}%."
                    ),
                    action="Put surplus cash to work via your Goals or Investments.",
                )
            )

    # R3: Budgets over 100% or 80-100%
    budgets = snapshot.get("budgets") or []
    over_budgets = [b for b in budgets if _d(b.get("utilisation")) > cfg["budget_over_pct"]]
    near_budgets = [
        b
        for b in budgets
        if cfg["budget_warn_pct"] <= _d(b.get("utilisation")) <= cfg["budget_over_pct"]
    ]
    if over_budgets:
        over_budgets.sort(key=lambda b: -_d(b.get("utilisation")))
        top_names = ", ".join(
            f"{b['name']} ({_d(b['utilisation']):.0f}%)" for b in over_budgets[:3]
        )
        insights.append(
            Insight(
                rule_id="R3",
                severity="medium",
                title="Budgets Exceeded",
                message=f"{len(over_budgets)} budget(s) exceeded 100%: {top_names}.",
                why="Fired because one or more category budgets exceeded 100% utilisation.",
                action="Inspect those category transactions and adjust limits or spending.",
            )
        )
    elif near_budgets:
        near_budgets.sort(key=lambda b: -_d(b.get("utilisation")))
        top_names = ", ".join(
            f"{b['name']} ({_d(b['utilisation']):.0f}%)" for b in near_budgets[:3]
        )
        insights.append(
            Insight(
                rule_id="R3",
                severity="low",
                title="Budgets Approaching Limit",
                message=f"{len(near_budgets)} budget(s) are at 80–100%: {top_names}.",
                why="Fired because category budget utilisation reached 80–100%.",
                action="Pace remaining spending in these categories for the rest of the month.",
            )
        )

    # R4: Expense spike > 15% above prior 3-month average
    prior_avg_exp = _d(snapshot.get("prior_3m_avg_expense"))
    if prior_avg_exp > ZERO and expense > ZERO:
        spike_pct = ((expense - prior_avg_exp) / prior_avg_exp) * HUNDRED
        if spike_pct > cfg["expense_spike_pct"]:
            top_cat = snapshot.get("top_increasing_category")
            cat_note = f" Top driver: {top_cat}." if top_cat else ""
            insights.append(
                Insight(
                    rule_id="R4",
                    severity="medium",
                    title="Spending Above Recent Average",
                    message=(
                        f"This month's expenses (₹{expense:,.2f}) are {spike_pct:.1f}% above "
                        f"your prior 3-month average (₹{prior_avg_exp:,.2f}).{cat_note}"
                    ),
                    why=(
                        "Fired because monthly expenses exceeded prior 3-month average by > "
                        f"{cfg['expense_spike_pct']}%."
                    ),
                    action=(
                        "Review recent expenses in Transactions to confirm if one-off "
                        "or recurring."
                    ),
                )
            )

    # R5: High-interest loans
    loans = snapshot.get("loans") or []
    raw_thresh = snapshot.get("high_interest_threshold_pct")
    hi_threshold = _d(raw_thresh or cfg["high_interest_threshold_pct"])
    hi_loans = [
        ln
        for ln in loans
        if _d(ln.get("outstanding")) > ZERO and _d(ln.get("annual_rate")) >= hi_threshold
    ]
    if hi_loans:
        hi_loans.sort(key=lambda ln: -_d(ln.get("annual_rate")))
        top_loan = hi_loans[0]
        top_rate = _d(top_loan["annual_rate"])
        est_yearly_int = sum(
            (_d(ln["outstanding"]) * _d(ln["annual_rate"]) / HUNDRED for ln in hi_loans),
            ZERO,
        )
        sev = "high" if top_rate >= cfg["high_interest_severe_pct"] else "medium"
        insights.append(
            Insight(
                rule_id="R5",
                severity=sev,
                title="High-Interest Debt Alert",
                message=(
                    f"{top_loan['name']} is at {top_rate:.2f}% p.a.; high-interest loans "
                    f"cost roughly ₹{est_yearly_int:,.2f}/year in interest."
                ),
                why=f"Fired because an active loan rate is >= your {hi_threshold:.2f}% threshold.",
                action="Simulate prepayments or Avalanche payoff in Debt to cut interest.",
            )
        )

    # R6: EMI-to-income ratio
    total_emi = sum(
        (_d(ln.get("emi")) for ln in loans if _d(ln.get("outstanding")) > ZERO),
        ZERO,
    )
    if income > ZERO and total_emi > ZERO:
        emi_ratio = (total_emi / income) * HUNDRED
        if emi_ratio > cfg["emi_income_high_pct"]:
            insights.append(
                Insight(
                    rule_id="R6",
                    severity="high",
                    title="Heavy Debt Service Ratio",
                    message=(
                        f"Total EMIs (₹{total_emi:,.2f}) are {emi_ratio:.1f}% of monthly "
                        f"income (common rule-of-thumb flags > 40% as high)."
                    ),
                    why="Fired because total active EMIs exceed 40% of monthly income.",
                    action="Avoid new debt and prioritise paying down the highest-rate loan.",
                )
            )
        elif emi_ratio > cfg["emi_income_medium_pct"]:
            insights.append(
                Insight(
                    rule_id="R6",
                    severity="medium",
                    title="Elevated Debt Service Ratio",
                    message=(
                        f"Total EMIs (₹{total_emi:,.2f}) take {emi_ratio:.1f}% of monthly "
                        f"income (common rule-of-thumb prefers <= 30%)."
                    ),
                    why="Fired because total active EMIs exceed 30% of monthly income.",
                    action="Compare Snowball vs. Avalanche strategies to free up cashflow sooner.",
                )
            )

    # R7: Emergency coverage
    avg_essential = _d(snapshot.get("avg_monthly_essential"))
    emg_coverage = _d(snapshot.get("emergency_coverage_months"))
    emg_target_months = _d(snapshot.get("emergency_target_months") or 6)
    has_emg_goal = bool(snapshot.get("has_emergency_goal"))
    if avg_essential > ZERO or has_emg_goal:
        if emg_coverage < cfg["emergency_low_months"]:
            insights.append(
                Insight(
                    rule_id="R7",
                    severity="high",
                    title="Low Emergency Fund Coverage",
                    message=(
                        f"Emergency savings cover {emg_coverage:.2f} months of essential "
                        f"spending (below 3 months)."
                    ),
                    why="Fired because emergency coverage is below 3.00 months.",
                    action="Prioritise Emergency Fund transfers on the Goals page.",
                )
            )
        elif emg_coverage < emg_target_months:
            insights.append(
                Insight(
                    rule_id="R7",
                    severity="medium",
                    title="Emergency Fund Building",
                    message=(
                        f"Emergency savings cover {emg_coverage:.2f} months toward your "
                        f"{emg_target_months:.0f}-month target."
                    ),
                    why="Fired because emergency coverage is between 3 months and your target.",
                    action="Keep monthly transfers steady until your full target is funded.",
                )
            )
        else:
            insights.append(
                Insight(
                    rule_id="R7",
                    severity="positive",
                    title="Emergency Fund Healthy",
                    message=(
                        f"Your emergency fund covers {emg_coverage:.2f} months, meeting your "
                        f"{emg_target_months:.0f}-month target."
                    ),
                    why="Fired because emergency coverage meets or exceeds your target months.",
                    action="Direct new monthly surplus toward long-term goals and investments.",
                )
            )

    # R8: Goals flagged Stretch or Unrealistic
    flagged_goals = [
        g
        for g in (snapshot.get("goals") or [])
        if g.get("feasibility") in {"Stretch", "Unrealistic"}
    ]
    if flagged_goals:
        names = ", ".join(f"{g['name']} ({g['feasibility']})" for g in flagged_goals[:3])
        insights.append(
            Insight(
                rule_id="R8",
                severity="medium",
                title="Goal Timelines Need Adjustment",
                message=f"Some goals look tight against recent surplus: {names}.",
                why="Fired because required monthly savings exceed your 3-month average surplus.",
                action="Test a later target date or smaller contribution in the Goal What-If tool.",
            )
        )

    # R9: Non-essential recurring > 10% of income
    nonessential_rec = _d(snapshot.get("nonessential_recurring_monthly"))
    if income > ZERO and nonessential_rec > ZERO:
        rec_pct = (nonessential_rec / income) * HUNDRED
        if rec_pct > cfg["nonessential_recurring_pct"]:
            top_items = snapshot.get("top_nonessential_recurring") or []
            item_note = f" Top items: {', '.join(top_items[:3])}." if top_items else ""
            insights.append(
                Insight(
                    rule_id="R9",
                    severity="low",
                    title="High Discretionary Subscriptions",
                    message=(
                        f"Non-essential recurring items (₹{nonessential_rec:,.2f}/mo) equal "
                        f"{rec_pct:.1f}% of income.{item_note}"
                    ),
                    why=(
                        "Fired because non-essential recurring items exceed "
                        f"{cfg['nonessential_recurring_pct']}% of income."
                    ),
                    action="Pause unused subscriptions on the Recurring page.",
                )
            )

    # R10: Ready to start investing
    surplus = income - spending
    inv_count = int(snapshot.get("investment_count", 0) or 0)
    if (
        surplus > ZERO
        and emg_coverage >= emg_target_months
        and not hi_loans
        and inv_count == 0
        and (avg_essential > ZERO or has_emg_goal)
    ):
        insights.append(
            Insight(
                rule_id="R10",
                severity="low",
                title="Ready to Start Investing",
                message=(
                    f"With a healthy emergency fund, no high-interest debt, and "
                    f"₹{surplus:,.2f} monthly surplus, you can begin investing."
                ),
                why=(
                    "Fired because surplus > 0, emergency fund is healthy, "
                    "no high-interest debt, and 0 investments recorded."
                ),
                action="Explore the Investment Category Guide and SIP projection tool.",
            )
        )

    # R11: No transactions this month
    if tx_count_month == 0:
        insights.append(
            Insight(
                rule_id="R11",
                severity="low",
                title="No Activity Logged This Month",
                message="You haven't logged any transactions for the current month yet.",
                why="Fired because current-month transaction count is 0.",
                action="Add your recent income and expenses so metrics and insights stay current.",
            )
        )

    insights.sort(key=lambda item: (SEVERITY_RANK.get(item.severity, 9), item.rule_id))
    return insights
