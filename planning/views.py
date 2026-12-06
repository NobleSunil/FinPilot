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
from finance.models import Loan, Transaction
from finance.services import loan_status
from planning.calculators.loans import emi as calculate_emi
from planning.calculators.loans import prepayment_effect, simulate_strategy
from planning.forms import LoanForm, RepaymentForm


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
            f'<span class="text-xs text-emerald-700 font-medium">'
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
            "repayment_form": RepaymentForm(),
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
    form = RepaymentForm(request.POST)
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
