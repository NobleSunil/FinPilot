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
    goal_status,
    investment_status,
    loan_status,
)
from planning.calculators.allocation import allocate
from planning.calculators.basic import budget_utilisation
from planning.calculators.goals import (
    emergency_coverage_months,
    emergency_target,
    months_to_goal,
    required_monthly,
)
from planning.calculators.growth import fv_sip, gain_pct, scenarios
from planning.calculators.loans import emi as calculate_emi
from planning.calculators.loans import prepayment_effect, simulate_strategy
from planning.forms import GoalForm, InvestmentForm, LoanForm, TransferContributionForm
from planning.investment_info import EXPECTED_RETURNS, INVESTMENT_GUIDE
from planning.models import AllocationPlan
from planning.services import actual_vs_plan, allocation_inputs, goal_feasibility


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
