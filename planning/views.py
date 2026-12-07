import calendar
from datetime import date
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.db.models import ProtectedError
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.mixins import onboarding_required
from accounts.models import FinancialProfile
from finance.models import Goal, Investment, Loan, Transaction
from finance.services import (
    avg_monthly_essential,
    avg_monthly_surplus,
    get_annual_report_data,
    get_monthly_report_data,
    get_report_years,
    goal_status,
    investment_status,
    loan_status,
)
from planning.calculators.allocation import allocate
from planning.calculators.basic import budget_utilisation
from planning.calculators.forecast import inflate, retirement, scenario_projections
from planning.calculators.goals import (
    emergency_coverage_months,
    emergency_target,
    months_to_goal,
    required_monthly,
)
from planning.calculators.growth import fv_sip, gain_pct, scenarios
from planning.calculators.loans import emi as calculate_emi
from planning.calculators.loans import prepayment_effect, simulate_strategy
from planning.forms import (
    GoalForm,
    InflationCalcForm,
    InvestmentForm,
    LoanForm,
    NetWorthForecastForm,
    RetirementForecastForm,
    TransferContributionForm,
)
from planning.insights import generate_insights
from planning.investment_info import EXPECTED_RETURNS, INVESTMENT_GUIDE
from planning.models import AllocationPlan
from planning.services import (
    actual_vs_plan,
    allocation_inputs,
    build_snapshot,
    forecast_defaults,
    goal_feasibility,
)


def _add_months(start: date, months: int) -> date:
    total = start.year * 12 + (start.month - 1) + months
    year = total // 12
    month = (total % 12) + 1
    day = min(start.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def _to_decimal_or(raw: str | None, default: Decimal) -> Decimal:
    if not raw:
        return default
    try:
        return Decimal(raw.strip())
    except (InvalidOperation, ValueError):
        return default


def _to_int_or(raw: str | None, default: int) -> int:
    if not raw:
        return default
    try:
        return int(raw.strip())
    except ValueError:
        return default


@onboarding_required
def debt_list_view(request):
    loans = Loan.objects.filter(user=request.user)
    rows = []
    total_outstanding = Decimal("0.00")
    total_principal_paid = Decimal("0.00")
    total_monthly_emi = Decimal("0.00")

    for loan in loans:
        st = loan_status(loan)
        rows.append(st)
        total_outstanding += st["outstanding"]
        total_principal_paid += st["principal_paid"]
        if not st["is_closed"]:
            total_monthly_emi += loan.emi_amount

    return render(
        request,
        "planning/debt_list.html",
        {
            "rows": rows,
            "total_outstanding": total_outstanding,
            "total_principal_paid": total_principal_paid,
            "total_monthly_emi": total_monthly_emi,
        },
    )


@onboarding_required
def loan_emi_preview_view(request):
    principal = _to_decimal_or(request.GET.get("original_amount"), Decimal("0"))
    rate = _to_decimal_or(request.GET.get("annual_rate"), Decimal("0"))
    months = _to_int_or(request.GET.get("tenure_months"), 0)
    if principal > Decimal("0") and rate >= Decimal("0") and months > 0:
        calculated = calculate_emi(principal, rate, months)
        return HttpResponse(
            f'<span class="text-xs text-[#800020] font-semibold">'
            f"Suggested EMI: ₹{calculated:,.2f}/mo</span>"
        )
    return HttpResponse("")


@onboarding_required
def loan_create_view(request):
    if request.method == "POST":
        form = LoanForm(request.POST)
        if form.is_valid():
            loan = form.save(commit=False)
            loan.user = request.user
            loan.save()
            messages.success(request, "Loan added.")
            return redirect("debt_detail", pk=loan.pk)
    else:
        form = LoanForm()
    return render(request, "planning/loan_form.html", {"form": form, "is_edit": False})


@onboarding_required
def loan_detail_view(request, pk: int):
    loan = get_object_or_404(Loan.objects.filter(user=request.user), pk=pk)
    st = loan_status(loan)
    today = timezone.localdate()
    debt_free_date = (
        _add_months(today, st["remaining_months"])
        if st["remaining_months"] is not None
        else None
    )
    schedule_rows = st["schedule"]["rows"]
    repayments = Transaction.objects.filter(
        user=request.user,
        kind=Transaction.Kind.TRANSFER,
        loan=loan,
    ).order_by("date", "id")

    desc_by_key = [(t.date, t.amount, t.description) for t in repayments]
    history_rows = []
    for idx, entry in enumerate(st["history"]):
        desc = desc_by_key[idx][2] if idx < len(desc_by_key) else ""
        history_rows.append({**entry, "description": desc})

    return render(
        request,
        "planning/debt_detail.html",
        {
            "loan": loan,
            "status": st,
            "debt_free_date": debt_free_date,
            "repayment_form": TransferContributionForm(),
            "history_rows": list(reversed(history_rows)),
            "schedule_rows": schedule_rows,
            "has_more_schedule": len(schedule_rows) > 12,
        },
    )


@onboarding_required
def loan_edit_view(request, pk: int):
    loan = get_object_or_404(Loan.objects.filter(user=request.user), pk=pk)
    if request.method == "POST":
        form = LoanForm(request.POST, instance=loan)
        if form.is_valid():
            form.save()
            messages.success(request, "Loan updated.")
            return redirect("debt_detail", pk=loan.pk)
    else:
        form = LoanForm(instance=loan)
    return render(
        request,
        "planning/loan_form.html",
        {"form": form, "is_edit": True, "loan": loan},
    )


@onboarding_required
@require_POST
def loan_delete_view(request, pk: int):
    loan = get_object_or_404(Loan.objects.filter(user=request.user), pk=pk)
    try:
        loan.delete()
        messages.success(request, "Loan deleted.")
        return redirect("debt_list")
    except ProtectedError:
        messages.error(
            request,
            "Cannot delete this loan because repayments are recorded against it.",
        )
        return redirect("debt_detail", pk=loan.pk)


@onboarding_required
@require_POST
def loan_repay_view(request, pk: int):
    loan = get_object_or_404(Loan.objects.filter(user=request.user), pk=pk)
    form = TransferContributionForm(request.POST)
    if form.is_valid():
        Transaction.objects.create(
            user=request.user,
            kind=Transaction.Kind.TRANSFER,
            loan=loan,
            amount=form.cleaned_data["amount"],
            date=form.cleaned_data["date"],
            description=form.cleaned_data["description"] or f"Repayment: {loan.name}",
        )
        messages.success(request, "Loan repayment recorded.")
    else:
        messages.error(request, "Please provide a valid repayment amount and date.")
    return redirect("debt_detail", pk=loan.pk)


@onboarding_required
def loan_simulate_view(request, pk: int):
    loan = get_object_or_404(Loan.objects.filter(user=request.user), pk=pk)
    st = loan_status(loan)
    extra_monthly = max(
        Decimal("0"), _to_decimal_or(request.GET.get("extra_monthly"), Decimal("0"))
    )
    lump_sum = max(Decimal("0"), _to_decimal_or(request.GET.get("lump_sum"), Decimal("0")))
    lump_month = _to_int_or(request.GET.get("lump_month"), 1)
    if lump_month < 1:
        lump_month = 1

    effect = prepayment_effect(
        st["outstanding"],
        loan.annual_rate,
        loan.emi_amount,
        extra_monthly=extra_monthly,
        lump_sum=lump_sum,
        lump_month=lump_month if lump_sum > Decimal("0") else None,
    )
    new_months = effect["with_prepayment"]["months"]
    new_debt_free_date = (
        _add_months(timezone.localdate(), new_months)
        if effect["with_prepayment"]["paid_off"]
        else None
    )
    return render(
        request,
        "planning/partials/loan_simulation.html",
        {
            "effect": effect,
            "new_debt_free_date": new_debt_free_date,
        },
    )


@onboarding_required
def debt_compare_view(request):
    loans = Loan.objects.filter(user=request.user)
    active_inputs = []
    for loan in loans:
        st = loan_status(loan)
        if st["outstanding"] > Decimal("0.00"):
            active_inputs.append(
                (loan.id, loan.name, st["outstanding"], loan.annual_rate, loan.emi_amount)
            )

    if len(active_inputs) < 2:
        return render(
            request,
            "planning/debt_compare.html",
            {"enough_loans": False, "active_count": len(active_inputs)},
        )

    min_budget = sum((item[4] for item in active_inputs), Decimal("0.00"))
    raw_budget = request.GET.get("monthly_budget")
    budget = _to_decimal_or(raw_budget, min_budget)
    error_msg = ""
    if budget < min_budget:
        error_msg = f"Monthly budget must be at least ₹{min_budget:,.2f} (sum of minimum EMIs)."
        budget = min_budget

    today = timezone.localdate()
    snowball = simulate_strategy(active_inputs, budget, "snowball")
    avalanche = simulate_strategy(active_inputs, budget, "avalanche")
    snowball["debt_free_date"] = (
        _add_months(today, snowball["months"]) if snowball["paid_off"] else None
    )
    avalanche["debt_free_date"] = (
        _add_months(today, avalanche["months"]) if avalanche["paid_off"] else None
    )
    interest_diff = snowball["total_interest"] - avalanche["total_interest"]

    return render(
        request,
        "planning/debt_compare.html",
        {
            "enough_loans": True,
            "min_budget": min_budget,
            "monthly_budget": budget,
            "error_msg": error_msg,
            "snowball": snowball,
            "avalanche": avalanche,
            "interest_diff": abs(interest_diff),
            "winner": (
                "avalanche"
                if interest_diff > Decimal("0.00")
                else ("snowball" if interest_diff < Decimal("0.00") else "tie")
            ),
        },
    )


def _emergency_adequacy(coverage_months: Decimal, target_months: int) -> str:
    if coverage_months < Decimal("3.00"):
        return "Low"
    if coverage_months < Decimal(target_months):
        return "Building"
    return "Healthy"


@onboarding_required
def goal_list_view(request):
    today = timezone.localdate()
    profile, _ = FinancialProfile.objects.get_or_create(user=request.user)
    avg_essential = avg_monthly_essential(request.user)
    avg_surplus = avg_monthly_surplus(request.user)
    suggested_emergency = emergency_target(avg_essential, profile.emergency_months)

    goals = Goal.objects.filter(user=request.user)
    emergency_card = None
    goal_rows = []

    for goal in goals:
        st = goal_status(goal, today=today)
        st["feasibility"] = goal_feasibility(st["required_monthly"], avg_surplus)
        if goal.goal_type == Goal.GoalType.EMERGENCY and goal.is_active:
            coverage = emergency_coverage_months(st["saved"], avg_essential)
            emergency_card = {
                **st,
                "coverage_months": coverage,
                "adequacy": _emergency_adequacy(coverage, profile.emergency_months),
            }
        else:
            goal_rows.append(st)

    recent_contributions = Transaction.objects.filter(
        user=request.user,
        kind=Transaction.Kind.TRANSFER,
        goal__isnull=False,
    ).select_related("goal")[:10]

    return render(
        request,
        "planning/goal_list.html",
        {
            "emergency_card": emergency_card,
            "suggested_emergency": suggested_emergency,
            "emergency_months": profile.emergency_months,
            "avg_essential": avg_essential,
            "avg_surplus": avg_surplus,
            "goal_rows": goal_rows,
            "all_goals": goals,
            "recent_contributions": recent_contributions,
        },
    )


@onboarding_required
def goal_create_view(request):
    if request.method == "POST":
        form = GoalForm(request.POST, user=request.user)
        if form.is_valid():
            goal = form.save(commit=False)
            goal.user = request.user
            goal.save()
            messages.success(request, "Goal created.")
            return redirect("goal_list")
    else:
        initial = {}
        if request.GET.get("goal_type") == Goal.GoalType.EMERGENCY:
            initial["goal_type"] = Goal.GoalType.EMERGENCY
            initial["name"] = "Emergency Fund"
        if request.GET.get("target_amount"):
            initial["target_amount"] = _to_decimal_or(
                request.GET.get("target_amount"), Decimal("0.00")
            )
        form = GoalForm(user=request.user, initial=initial)
    return render(request, "planning/goal_form.html", {"form": form, "is_edit": False})


@onboarding_required
def goal_detail_view(request, pk: int):
    goal = get_object_or_404(Goal.objects.filter(user=request.user), pk=pk)
    st = goal_status(goal)
    avg_surplus = avg_monthly_surplus(request.user)
    st["feasibility"] = goal_feasibility(st["required_monthly"], avg_surplus)
    contributions = Transaction.objects.filter(
        user=request.user,
        kind=Transaction.Kind.TRANSFER,
        goal=goal,
    )
    return render(
        request,
        "planning/goal_detail.html",
        {
            "goal": goal,
            "status": st,
            "avg_surplus": avg_surplus,
            "contributions": contributions,
            "contribution_form": TransferContributionForm(),
        },
    )


@onboarding_required
def goal_edit_view(request, pk: int):
    goal = get_object_or_404(Goal.objects.filter(user=request.user), pk=pk)
    if request.method == "POST":
        form = GoalForm(request.POST, instance=goal, user=request.user)
        if form.is_valid():
            form.save()
            messages.success(request, "Goal updated.")
            return redirect("goal_detail", pk=goal.pk)
    else:
        form = GoalForm(instance=goal, user=request.user)
    return render(
        request,
        "planning/goal_form.html",
        {"form": form, "is_edit": True, "goal": goal},
    )


@onboarding_required
@require_POST
def goal_delete_view(request, pk: int):
    goal = get_object_or_404(Goal.objects.filter(user=request.user), pk=pk)
    try:
        goal.delete()
        messages.success(request, "Goal deleted.")
        return redirect("goal_list")
    except ProtectedError:
        messages.error(
            request,
            "Cannot delete this goal because contributions are linked to it.",
        )
        return redirect("goal_detail", pk=goal.pk)


@onboarding_required
@require_POST
def goal_contribute_view(request, pk: int):
    goal = get_object_or_404(Goal.objects.filter(user=request.user), pk=pk)
    form = TransferContributionForm(request.POST)
    if form.is_valid():
        Transaction.objects.create(
            user=request.user,
            kind=Transaction.Kind.TRANSFER,
            goal=goal,
            amount=form.cleaned_data["amount"],
            date=form.cleaned_data["date"],
            description=form.cleaned_data["description"] or f"Contribution: {goal.name}",
        )
        messages.success(request, "Goal contribution recorded.")
    else:
        messages.error(request, "Please provide a valid contribution amount and date.")
    return redirect("goal_detail", pk=goal.pk)


@onboarding_required
@require_POST
def goal_use_suggested_view(request, pk: int):
    goal = get_object_or_404(Goal.objects.filter(user=request.user), pk=pk)
    profile, _ = FinancialProfile.objects.get_or_create(user=request.user)
    suggested = emergency_target(avg_monthly_essential(request.user), profile.emergency_months)
    if suggested > Decimal("0.00"):
        goal.target_amount = suggested
        goal.save(update_fields=["target_amount"])
        messages.success(request, f"Emergency fund target updated to ₹{suggested:,.2f}.")
    else:
        messages.warning(
            request,
            "Add essential expenses or recurring bills first to compute a suggested target.",
        )
    return redirect("goal_list")


@onboarding_required
def goal_what_if_view(request):
    goal_id = request.GET.get("goal_id", "")
    saved = Decimal("0.00")
    target = _to_decimal_or(request.GET.get("target_amount"), Decimal("0.00"))
    goal_name = "Custom Goal"

    if goal_id.isdigit():
        goal = get_object_or_404(Goal.objects.filter(user=request.user), pk=int(goal_id))
        st = goal_status(goal)
        saved = st["saved"]
        target = goal.target_amount
        goal_name = goal.name

    monthly = max(Decimal("0.00"), _to_decimal_or(request.GET.get("monthly_amount"), Decimal("0")))
    target_date_raw = request.GET.get("target_date", "").strip()
    today = timezone.localdate()

    months_eta = months_to_goal(target, saved, monthly) if target > Decimal("0") else None
    eta_date = _add_months(today, months_eta) if months_eta is not None else None

    req_for_date = None
    if target_date_raw and target > Decimal("0"):
        try:
            td = date.fromisoformat(target_date_raw)
            months_until = max(1, (td.year - today.year) * 12 + (td.month - today.month))
            req_for_date = required_monthly(target, saved, months_until)
        except ValueError:
            req_for_date = None

    return render(
        request,
        "planning/partials/goal_what_if.html",
        {
            "goal_name": goal_name,
            "target": target,
            "saved": saved,
            "monthly": monthly,
            "months_eta": months_eta,
            "eta_date": eta_date,
            "req_for_date": req_for_date,
        },
    )


def _build_projection_context(
    monthly: Decimal,
    years: int,
    rate_pct: Decimal,
) -> dict:
    months = years * 12
    total_invested = fv_sip(monthly, Decimal("0"), months)
    projected_value = fv_sip(monthly, rate_pct, months)
    scen = scenarios(monthly, rate_pct, months)

    labels = [f"Yr {y}" for y in range(1, years + 1)]
    con_series = []
    mod_series = []
    opt_series = []
    for y in range(1, years + 1):
        yr_scen = scenarios(monthly, rate_pct, y * 12)
        con_series.append(float(yr_scen["conservative"]["value"]))
        mod_series.append(float(yr_scen["moderate"]["value"]))
        opt_series.append(float(yr_scen["optimistic"]["value"]))

    return {
        "monthly": monthly,
        "years": years,
        "rate_pct": rate_pct,
        "total_invested": total_invested,
        "projected_value": projected_value,
        "scenarios": scen,
        "chart_data": {
            "labels": labels,
            "conservative": con_series,
            "moderate": mod_series,
            "optimistic": opt_series,
        },
    }


@onboarding_required
def investment_list_view(request):
    investments = Investment.objects.filter(user=request.user)
    rows = []
    total_invested = Decimal("0.00")
    total_value = Decimal("0.00")

    for inv in investments:
        st = investment_status(inv)
        rows.append(st)
        total_invested += st["invested"]
        total_value += st["value"]

    total_gain_loss = total_value - total_invested
    total_gain_loss_pct = gain_pct(total_invested, total_value)

    guide_cards = [
        {
            "code": code,
            **meta,
            "default_return": EXPECTED_RETURNS[code],
        }
        for code, meta in INVESTMENT_GUIDE.items()
    ]
    expected_returns_json = {k: str(v) for k, v in EXPECTED_RETURNS.items()}
    default_projection = _build_projection_context(
        Decimal("10000.00"),
        10,
        EXPECTED_RETURNS[Investment.CategoryChoice.INDEX],
    )

    return render(
        request,
        "planning/investment_list.html",
        {
            "rows": rows,
            "total_invested": total_invested,
            "total_value": total_value,
            "total_gain_loss": total_gain_loss,
            "total_gain_loss_pct": total_gain_loss_pct,
            "guide_cards": guide_cards,
            "expected_returns": expected_returns_json,
            "category_choices": Investment.CategoryChoice.choices,
            "projection": default_projection,
        },
    )


@onboarding_required
def investment_create_view(request):
    if request.method == "POST":
        form = InvestmentForm(request.POST)
        if form.is_valid():
            inv = form.save(commit=False)
            inv.user = request.user
            inv.save()
            messages.success(request, "Investment added.")
            return redirect("investment_list")
    else:
        form = InvestmentForm()
    return render(request, "planning/investment_form.html", {"form": form, "is_edit": False})


@onboarding_required
def investment_detail_view(request, pk: int):
    inv = get_object_or_404(Investment.objects.filter(user=request.user), pk=pk)
    st = investment_status(inv)
    contributions = Transaction.objects.filter(
        user=request.user,
        kind=Transaction.Kind.TRANSFER,
        investment=inv,
    )
    return render(
        request,
        "planning/investment_detail.html",
        {
            "investment": inv,
            "status": st,
            "contributions": contributions,
            "contribution_form": TransferContributionForm(),
        },
    )


@onboarding_required
def investment_edit_view(request, pk: int):
    inv = get_object_or_404(Investment.objects.filter(user=request.user), pk=pk)
    if request.method == "POST":
        form = InvestmentForm(request.POST, instance=inv)
        if form.is_valid():
            form.save()
            messages.success(request, "Investment updated.")
            return redirect("investment_detail", pk=inv.pk)
    else:
        form = InvestmentForm(instance=inv)
    return render(
        request,
        "planning/investment_form.html",
        {"form": form, "is_edit": True, "investment": inv},
    )


@onboarding_required
@require_POST
def investment_delete_view(request, pk: int):
    inv = get_object_or_404(Investment.objects.filter(user=request.user), pk=pk)
    try:
        inv.delete()
        messages.success(request, "Investment deleted.")
        return redirect("investment_list")
    except ProtectedError:
        messages.error(
            request,
            "Cannot delete this investment because contributions are linked to it.",
        )
        return redirect("investment_detail", pk=inv.pk)


@onboarding_required
@require_POST
def investment_contribute_view(request, pk: int):
    inv = get_object_or_404(Investment.objects.filter(user=request.user), pk=pk)
    form = TransferContributionForm(request.POST)
    if form.is_valid():
        Transaction.objects.create(
            user=request.user,
            kind=Transaction.Kind.TRANSFER,
            investment=inv,
            amount=form.cleaned_data["amount"],
            date=form.cleaned_data["date"],
            description=form.cleaned_data["description"] or f"Contribution: {inv.name}",
        )
        messages.success(request, "Investment contribution recorded.")
    else:
        messages.error(request, "Please provide a valid contribution amount and date.")
    return redirect("investment_detail", pk=inv.pk)


@onboarding_required
def investment_project_view(request):
    monthly = max(
        Decimal("0.00"),
        _to_decimal_or(request.GET.get("monthly_amount"), Decimal("10000")),
    )
    years = max(1, min(50, _to_int_or(request.GET.get("years"), 10)))
    raw_rate = _to_decimal_or(request.GET.get("expected_return_pct"), Decimal("11"))
    rate = max(Decimal("0.00"), min(Decimal("100.00"), raw_rate))
    ctx = _build_projection_context(monthly, years, rate)
    return render(request, "planning/partials/investment_projection.html", {"projection": ctx})


@onboarding_required
def allocation_view(request):
    today = timezone.localdate()
    month_first = today.replace(day=1)
    alloc_in = allocation_inputs(request.user, today=today)
    has_income = alloc_in.income > Decimal("0.00")

    result = allocate(alloc_in) if has_income else None
    line_rows = []
    committed = Decimal("0.00")
    wants_amt = Decimal("0.00")
    available_after_wants = Decimal("0.00")
    chart_data = {"labels": [], "values": []}

    if result is not None:
        by_key = {ln.key: ln.amount for ln in result.lines}
        committed = by_key.get("essentials", Decimal("0.00")) + by_key.get(
            "mandatory_emis", Decimal("0.00")
        )
        wants_amt = by_key.get("wants", Decimal("0.00"))
        available_after_wants = max(
            Decimal("0.00"), alloc_in.income - committed - wants_amt
        )

        for ln in result.lines:
            pct = budget_utilisation(ln.amount, alloc_in.income)
            line_rows.append(
                {
                    "key": ln.key,
                    "label": ln.label,
                    "amount": ln.amount,
                    "pct": pct,
                    "reason": ln.reason,
                }
            )
            if ln.amount > Decimal("0.00"):
                chart_data["labels"].append(ln.label)
                chart_data["values"].append(float(ln.amount))

        if result.unallocated > Decimal("0.00"):
            chart_data["labels"].append("Unallocated (Cash Buffer)")
            chart_data["values"].append(float(result.unallocated))

    avp = actual_vs_plan(request.user, month_first) if has_income else None
    saved_plans = AllocationPlan.objects.filter(user=request.user)[:6]

    return render(
        request,
        "planning/allocation.html",
        {
            "month_label": month_first.strftime("%B %Y"),
            "has_income": has_income,
            "income": alloc_in.income,
            "committed": committed,
            "wants_amt": wants_amt,
            "available_after_wants": available_after_wants,
            "result": result,
            "line_rows": line_rows,
            "unallocated_pct": (
                budget_utilisation(result.unallocated, alloc_in.income)
                if result is not None
                else Decimal("0.00")
            ),
            "chart_data": chart_data,
            "avp": avp,
            "saved_plans": saved_plans,
        },
    )


@onboarding_required
@require_POST
def allocation_save_view(request):
    today = timezone.localdate()
    month_first = today.replace(day=1)
    alloc_in = allocation_inputs(request.user, today=today)
    if alloc_in.income <= Decimal("0.00"):
        messages.error(
            request,
            "Add active recurring income or income transactions before saving a plan.",
        )
        return redirect("allocation")

    result = allocate(alloc_in)
    serialized_lines = [
        {
            "key": ln.key,
            "label": ln.label,
            "amount": str(ln.amount),
            "reason": ln.reason,
        }
        for ln in result.lines
    ]
    if result.unallocated > Decimal("0.00"):
        serialized_lines.append(
            {
                "key": "unallocated",
                "label": "Unallocated (Cash Buffer)",
                "amount": str(result.unallocated),
                "reason": "Remaining unallocated cash buffer.",
            }
        )

    AllocationPlan.objects.update_or_create(
        user=request.user,
        month=month_first,
        defaults={
            "income": alloc_in.income,
            "is_deficit": result.is_deficit,
            "lines": serialized_lines,
        },
    )
    messages.success(request, f"Saved allocation plan for {month_first:%B %Y}.")
    return redirect("allocation")


def _build_nw_context(start_nw: Decimal, data: dict) -> dict:
    scen = scenario_projections(
        start_net_worth=start_nw,
        monthly_income=data["monthly_income"],
        monthly_expense=data["monthly_expense"],
        years=data["years"],
        salary_growth_pct=data["salary_growth_pct"],
        expense_growth_pct=data["expense_growth_pct"],
        annual_return_pct=data["annual_return_pct"],
    )
    years = data["years"]
    milestone_years = [y for y in (5, 10, 20) if y <= years]
    if years not in milestone_years:
        milestone_years.append(years)

    milestones = []
    for y in milestone_years:
        milestones.append(
            {
                "year": y,
                "conservative": scen["conservative"]["rows"][y - 1]["net_worth"],
                "moderate": scen["moderate"]["rows"][y - 1]["net_worth"],
                "optimistic": scen["optimistic"]["rows"][y - 1]["net_worth"],
            }
        )

    chart_data = {
        "labels": [f"Yr {r['year']}" for r in scen["moderate"]["rows"]],
        "conservative": [float(r["net_worth"]) for r in scen["conservative"]["rows"]],
        "moderate": [float(r["net_worth"]) for r in scen["moderate"]["rows"]],
        "optimistic": [float(r["net_worth"]) for r in scen["optimistic"]["rows"]],
    }
    return {"scenarios": scen, "milestones": milestones, "chart_data": chart_data}


def _build_retirement_context(data: dict) -> dict:
    base_rate = data["pre_return_pct"]
    two = Decimal("2")
    scen_rates = [
        ("Conservative", max(Decimal("0.00"), base_rate - two)),
        ("Moderate", max(Decimal("0.00"), base_rate)),
        ("Optimistic", max(Decimal("0.00"), base_rate + two)),
    ]
    base_res = retirement(
        current_monthly_expense=data["monthly_expense"],
        current_age=data["current_age"],
        retirement_age=data["retirement_age"],
        retirement_years=data["retirement_years"],
        inflation_pct=data["inflation_pct"],
        pre_return_pct=base_rate,
        post_return_pct=data["post_return_pct"],
        existing_savings=data["existing_savings"],
        monthly_contribution=data["monthly_contribution"],
    )
    scen_rows = []
    for label, rate in scen_rates:
        r = retirement(
            current_monthly_expense=data["monthly_expense"],
            current_age=data["current_age"],
            retirement_age=data["retirement_age"],
            retirement_years=data["retirement_years"],
            inflation_pct=data["inflation_pct"],
            pre_return_pct=rate,
            post_return_pct=data["post_return_pct"],
            existing_savings=data["existing_savings"],
            monthly_contribution=data["monthly_contribution"],
        )
        scen_rows.append({"label": label, "rate": rate, **r})
    return {"result": base_res, "scenarios": scen_rows}


@onboarding_required
def forecast_view(request):
    defaults = forecast_defaults(request.user)
    nw_initial = {
        "years": 20,
        "monthly_income": defaults["monthly_income"],
        "monthly_expense": defaults["monthly_expense"],
        "salary_growth_pct": defaults["salary_growth_pct"],
        "expense_growth_pct": defaults["expense_growth_pct"],
        "annual_return_pct": defaults["expected_return_pct"],
    }
    nw_form = NetWorthForecastForm(initial=nw_initial)
    nw_ctx = _build_nw_context(defaults["start_net_worth"], nw_initial)

    ret_initial = {
        "current_age": defaults["current_age"],
        "retirement_age": defaults["retirement_age"],
        "retirement_years": defaults["retirement_years"],
        "monthly_expense": defaults["monthly_expense"] or Decimal("30000.00"),
        "inflation_pct": defaults["inflation_pct"],
        "pre_return_pct": defaults["expected_return_pct"],
        "post_return_pct": defaults["post_retirement_return_pct"],
        "existing_savings": defaults["existing_investment_value"],
        "monthly_contribution": defaults["avg_investment_contribution"],
    }
    ret_form = RetirementForecastForm(initial=ret_initial)
    ret_ctx = None
    if (
        defaults["current_age"] is not None
        and defaults["retirement_age"] is not None
        and defaults["retirement_age"] > defaults["current_age"]
        and ret_initial["monthly_expense"] > Decimal("0.00")
    ):
        ret_ctx = _build_retirement_context(ret_initial)

    inf_initial = {
        "amount": Decimal("100000.00"),
        "inflation_pct": defaults["inflation_pct"],
        "years": 10,
    }
    inf_form = InflationCalcForm(initial=inf_initial)
    inf_value = inflate(inf_initial["amount"], inf_initial["inflation_pct"], inf_initial["years"])

    return render(
        request,
        "planning/forecast.html",
        {
            "defaults": defaults,
            "nw_form": nw_form,
            "nw_ctx": nw_ctx,
            "ret_form": ret_form,
            "ret_ctx": ret_ctx,
            "inf_form": inf_form,
            "inf_value": inf_value,
            "inf_years": inf_initial["years"],
            "inf_amount": inf_initial["amount"],
        },
    )


@onboarding_required
def forecast_net_worth_view(request):
    defaults = forecast_defaults(request.user)
    form = NetWorthForecastForm(request.GET or None)
    if form.is_valid():
        ctx = _build_nw_context(defaults["start_net_worth"], form.cleaned_data)
        return render(
            request,
            "planning/partials/net_worth_projection.html",
            {"nw_ctx": ctx, "form_errors": None},
        )
    return render(
        request,
        "planning/partials/net_worth_projection.html",
        {"nw_ctx": None, "form_errors": form.errors},
    )


@onboarding_required
def forecast_retirement_view(request):
    data_source = request.POST if request.method == "POST" else request.GET
    form = RetirementForecastForm(data_source or None)
    if form.is_valid():
        ctx = _build_retirement_context(form.cleaned_data)
        return render(
            request,
            "planning/partials/retirement_result.html",
            {"ret_ctx": ctx, "ret_errors": None},
        )
    return render(
        request,
        "planning/partials/retirement_result.html",
        {"ret_ctx": None, "ret_errors": form.errors},
    )


@onboarding_required
def forecast_inflate_view(request):
    form = InflationCalcForm(request.GET or None)
    if form.is_valid():
        d = form.cleaned_data
        val = inflate(d["amount"], d["inflation_pct"], d["years"])
        return render(
            request,
            "planning/partials/inflate_result.html",
            {"inf_value": val, "inf_years": d["years"], "inf_amount": d["amount"]},
        )
    return render(
        request,
        "planning/partials/inflate_result.html",
        {"inf_errors": form.errors},
    )


@onboarding_required
def insights_view(request):
    snap = build_snapshot(request.user)
    all_insights = generate_insights(snap)

    groups = [
        ("high", "High Priority", [i for i in all_insights if i.severity == "high"]),
        ("medium", "Medium Priority", [i for i in all_insights if i.severity == "medium"]),
        ("low", "Suggestions & Prompts", [i for i in all_insights if i.severity == "low"]),
        ("positive", "Positive Highlights", [i for i in all_insights if i.severity == "positive"]),
    ]
    non_empty_groups = [
        {"severity": sev, "title": title, "items": items}
        for sev, title, items in groups
        if items
    ]
    return render(
        request,
        "planning/insights.html",
        {
            "insights": all_insights,
            "groups": non_empty_groups,
        },
    )


def _parse_month_param(raw: str | None, fallback: date) -> date:
    if not raw:
        return fallback.replace(day=1)
    try:
        parts = raw.strip().split("-")
        return date(int(parts[0]), int(parts[1]), 1)
    except (ValueError, IndexError):
        return fallback.replace(day=1)


def _parse_year_param(raw: str | None, fallback_year: int) -> int:
    if not raw:
        return fallback_year
    try:
        year = int(raw.strip())
        if 1900 <= year <= 2100:
            return year
    except ValueError:
        pass
    return fallback_year


@onboarding_required
def reports_view(request):
    today = timezone.localdate()
    years = get_report_years(request.user, today=today)
    return render(
        request,
        "planning/reports.html",
        {
            "default_month": today.strftime("%Y-%m"),
            "years": years,
            "default_year": years[0],
        },
    )


@onboarding_required
def report_monthly_view(request):
    today = timezone.localdate()
    month_first = _parse_month_param(request.GET.get("month"), today)
    report = get_monthly_report_data(request.user, month_first, today=today)
    saved_plan = AllocationPlan.objects.filter(
        user=request.user, month=month_first
    ).first()
    return render(
        request,
        "planning/report_monthly.html",
        {
            "report": report,
            "saved_plan": saved_plan,
        },
    )


@onboarding_required
def report_annual_view(request):
    today = timezone.localdate()
    year = _parse_year_param(request.GET.get("year"), today.year)
    report = get_annual_report_data(request.user, year, today=today)
    return render(
        request,
        "planning/report_annual.html",
        {
            "report": report,
        },
    )
