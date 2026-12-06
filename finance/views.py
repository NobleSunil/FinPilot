from datetime import date, datetime

from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import ProtectedError
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.mixins import onboarding_required
from finance.forms import BudgetForm, CategoryForm, RecurringItemForm, TransactionForm
from finance.models import Budget, Category, RecurringItem, Transaction
from finance.services import filter_transactions, get_budget_summary, get_recurring_summary


def _parse_date(value: str) -> date | None:
    if not value:
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError:
        return None


def _parse_month(value: str) -> date:
    if value:
        try:
            return datetime.strptime(value, "%Y-%m").date().replace(day=1)
        except ValueError:
            pass
    return timezone.localdate().replace(day=1)


def _category_kinds_map(user) -> dict[str, str]:
    return {
        str(c.id): c.kind
        for c in Category.objects.filter(user=user).only("id", "kind")
    }


@onboarding_required
def transaction_list_view(request):
    q = request.GET.get("q", "")
    kind = request.GET.get("kind", "")
    category_id = request.GET.get("category", "")
    date_from = _parse_date(request.GET.get("date_from", ""))
    date_to = _parse_date(request.GET.get("date_to", ""))

    qs, totals = filter_transactions(
        request.user,
        q=q,
        kind=kind,
        category_id=category_id,
        date_from=date_from,
        date_to=date_to,
    )
    paginator = Paginator(qs, 20)
    page_obj = paginator.get_page(request.GET.get("page"))

    query_params = request.GET.copy()
    query_params.pop("page", None)

    context = {
        "page_obj": page_obj,
        "totals": totals,
        "categories": Category.objects.filter(user=request.user),
        "filters": {
            "q": q,
            "kind": kind,
            "category": category_id,
            "date_from": request.GET.get("date_from", ""),
            "date_to": request.GET.get("date_to", ""),
        },
        "query_string": query_params.urlencode(),
    }
    if request.headers.get("HX-Request") == "true":
        return render(request, "finance/partials/transaction_table.html", context)
    return render(request, "finance/transaction_list.html", context)


@onboarding_required
def transaction_create_view(request):
    if request.method == "POST":
        form = TransactionForm(request.POST, user=request.user)
        if form.is_valid():
            tx = form.save(commit=False)
            tx.user = request.user
            tx.save()
            messages.success(request, "Transaction added.")
            return redirect("transaction_list")
    else:
        form = TransactionForm(
            user=request.user,
            initial={"kind": Transaction.Kind.EXPENSE, "date": timezone.localdate()},
        )
    return render(
        request,
        "finance/transaction_form.html",
        {
            "form": form,
            "is_edit": False,
            "category_kinds": _category_kinds_map(request.user),
        },
    )


@onboarding_required
def transaction_edit_view(request, pk: int):
    tx = get_object_or_404(Transaction.objects.filter(user=request.user), pk=pk)
    if tx.kind == Transaction.Kind.TRANSFER:
        messages.info(
            request,
            "Transfer transactions are managed from Debt, Goals, or Investments.",
        )
        return redirect("transaction_list")
    if request.method == "POST":
        form = TransactionForm(request.POST, instance=tx, user=request.user)
        if form.is_valid():
            form.save()
            messages.success(request, "Transaction updated.")
            return redirect("transaction_list")
    else:
        form = TransactionForm(instance=tx, user=request.user)
    return render(
        request,
        "finance/transaction_form.html",
        {
            "form": form,
            "is_edit": True,
            "category_kinds": _category_kinds_map(request.user),
        },
    )


@onboarding_required
@require_POST
def transaction_delete_view(request, pk: int):
    tx = get_object_or_404(Transaction.objects.filter(user=request.user), pk=pk)
    tx.delete()
    messages.success(request, "Transaction deleted.")
    return redirect("transaction_list")


@onboarding_required
def category_list_view(request):
    categories = Category.objects.filter(user=request.user)
    return render(request, "finance/category_list.html", {"categories": categories})


@onboarding_required
def category_create_view(request):
    if request.method == "POST":
        form = CategoryForm(request.POST, user=request.user)
        if form.is_valid():
            cat = form.save(commit=False)
            cat.user = request.user
            cat.save()
            messages.success(request, "Category added.")
            return redirect("category_list")
    else:
        form = CategoryForm(user=request.user)
    return render(request, "finance/category_form.html", {"form": form, "is_edit": False})


@onboarding_required
def category_edit_view(request, pk: int):
    cat = get_object_or_404(Category.objects.filter(user=request.user), pk=pk)
    if request.method == "POST":
        form = CategoryForm(request.POST, instance=cat, user=request.user)
        if form.is_valid():
            form.save()
            messages.success(request, "Category updated.")
            return redirect("category_list")
    else:
        form = CategoryForm(instance=cat, user=request.user)
    return render(request, "finance/category_form.html", {"form": form, "is_edit": True})


@onboarding_required
@require_POST
def category_delete_view(request, pk: int):
    cat = get_object_or_404(Category.objects.filter(user=request.user), pk=pk)
    try:
        cat.delete()
        messages.success(request, "Category deleted.")
    except ProtectedError:
        messages.error(
            request,
            "Cannot delete this category while transactions or recurring items use it.",
        )
    return redirect("category_list")


@onboarding_required
def budget_list_view(request):
    selected_month = _parse_month(request.GET.get("month", ""))
    summary = get_budget_summary(request.user, selected_month)
    return render(
        request,
        "finance/budget_list.html",
        {
            "summary": summary,
            "month_param": selected_month.strftime("%Y-%m"),
        },
    )


@onboarding_required
def budget_create_view(request):
    initial_month = _parse_month(request.GET.get("month", ""))
    if request.method == "POST":
        form = BudgetForm(request.POST, user=request.user)
        if form.is_valid():
            budget = form.save(commit=False)
            budget.user = request.user
            budget.save()
            messages.success(request, "Budget saved.")
            return redirect(f"/budgets/?month={budget.month:%Y-%m}")
    else:
        form = BudgetForm(user=request.user, initial={"month": initial_month})
    return render(request, "finance/budget_form.html", {"form": form, "is_edit": False})


@onboarding_required
def budget_edit_view(request, pk: int):
    budget = get_object_or_404(Budget.objects.filter(user=request.user), pk=pk)
    if request.method == "POST":
        form = BudgetForm(request.POST, instance=budget, user=request.user)
        if form.is_valid():
            saved = form.save()
            messages.success(request, "Budget updated.")
            return redirect(f"/budgets/?month={saved.month:%Y-%m}")
    else:
        form = BudgetForm(instance=budget, user=request.user)
    return render(request, "finance/budget_form.html", {"form": form, "is_edit": True})


@onboarding_required
@require_POST
def budget_delete_view(request, pk: int):
    budget = get_object_or_404(Budget.objects.filter(user=request.user), pk=pk)
    month_str = budget.month.strftime("%Y-%m")
    budget.delete()
    messages.success(request, "Budget deleted.")
    return redirect(f"/budgets/?month={month_str}")


@onboarding_required
def recurring_list_view(request):
    summary = get_recurring_summary(request.user)
    return render(request, "finance/recurring_list.html", {"summary": summary})


@onboarding_required
def recurring_create_view(request):
    if request.method == "POST":
        form = RecurringItemForm(request.POST, user=request.user)
        if form.is_valid():
            item = form.save(commit=False)
            item.user = request.user
            item.save()
            messages.success(request, "Recurring item added.")
            return redirect("recurring_list")
    else:
        form = RecurringItemForm(
            user=request.user,
            initial={"kind": RecurringItem.Kind.EXPENSE},
        )
    return render(
        request,
        "finance/recurring_form.html",
        {
            "form": form,
            "is_edit": False,
            "category_kinds": _category_kinds_map(request.user),
        },
    )


@onboarding_required
def recurring_edit_view(request, pk: int):
    item = get_object_or_404(RecurringItem.objects.filter(user=request.user), pk=pk)
    if request.method == "POST":
        form = RecurringItemForm(request.POST, instance=item, user=request.user)
        if form.is_valid():
            form.save()
            messages.success(request, "Recurring item updated.")
            return redirect("recurring_list")
    else:
        form = RecurringItemForm(instance=item, user=request.user)
    return render(
        request,
        "finance/recurring_form.html",
        {
            "form": form,
            "is_edit": True,
            "category_kinds": _category_kinds_map(request.user),
        },
    )


@onboarding_required
@require_POST
def recurring_delete_view(request, pk: int):
    item = get_object_or_404(RecurringItem.objects.filter(user=request.user), pk=pk)
    item.delete()
    messages.success(request, "Recurring item deleted.")
    return redirect("recurring_list")


@onboarding_required
@require_POST
def recurring_toggle_view(request, pk: int):
    item = get_object_or_404(RecurringItem.objects.filter(user=request.user), pk=pk)
    item.is_active = not item.is_active
    item.save(update_fields=["is_active"])
    state_label = "activated" if item.is_active else "paused"
    messages.success(request, f"Recurring item {state_label}.")
    return redirect("recurring_list")
