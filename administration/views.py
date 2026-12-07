from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Exists, OuterRef, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from accounts.mixins import onboarding_required
from accounts.models import FinancialProfile
from administration.forms import (
    DefaultCategoryForm,
    FeedbackUpdateForm,
    SystemDefaultsForm,
    UserFeedbackForm,
)
from administration.models import AdminActionLog, DefaultCategory, SystemDefaults, UserFeedback
from administration.permissions import staff_required, superuser_required
from administration.services import (
    add_default_category,
    delete_default_category,
    delete_user,
    platform_stats,
    set_staff,
    set_user_active,
    submit_feedback,
    toggle_default_category,
    update_default_category,
    update_defaults,
    update_feedback_status,
)

User = get_user_model()


@staff_required
def staff_dashboard_view(request):
    stats = platform_stats()
    recent_logs = AdminActionLog.objects.select_related("actor", "target_user")[:5]
    return render(
        request,
        "administration/dashboard.html",
        {
            "stats": stats,
            "recent_logs": recent_logs,
        },
    )


@staff_required
def staff_user_list_view(request):
    q = request.GET.get("q", "").strip()
    status_filter = request.GET.get("status", "all").strip()

    users_qs = (
        User.objects.annotate(
            onboarded=Exists(
                FinancialProfile.objects.filter(
                    user_id=OuterRef("pk"), onboarding_completed=True
                )
            )
        )
        .only(
            "id",
            "username",
            "email",
            "date_joined",
            "last_login",
            "is_active",
            "is_staff",
            "is_superuser",
        )
        .order_by("-date_joined", "id")
    )
    if q:
        users_qs = users_qs.filter(Q(username__icontains=q) | Q(email__icontains=q))
    if status_filter == "active":
        users_qs = users_qs.filter(is_active=True)
    elif status_filter == "inactive":
        users_qs = users_qs.filter(is_active=False)
    elif status_filter == "staff":
        users_qs = users_qs.filter(is_staff=True)

    paginator = Paginator(users_qs, 20)
    page_obj = paginator.get_page(request.GET.get("page"))

    ctx = {
        "page_obj": page_obj,
        "q": q,
        "status_filter": status_filter,
    }
    if request.headers.get("HX-Request") == "true":
        return render(request, "administration/partials/user_table.html", ctx)
    return render(request, "administration/user_list.html", ctx)


@staff_required
@require_POST
def staff_user_toggle_active_view(request, pk: int):
    target = get_object_or_404(User, pk=pk)
    try:
        set_user_active(request.user, target, not target.is_active)
        state = "activated" if target.is_active else "deactivated"
        messages.success(request, f"Account '{target.username}' {state}.")
    except ValidationError as exc:
        messages.error(request, exc.messages[0])
    return redirect("administration:user_list")


@superuser_required
@require_POST
def staff_user_toggle_staff_view(request, pk: int):
    target = get_object_or_404(User, pk=pk)
    try:
        set_staff(request.user, target, not target.is_staff)
        verb = "granted to" if target.is_staff else "revoked from"
        messages.success(request, f"Admin access {verb} '{target.username}'.")
    except ValidationError as exc:
        messages.error(request, exc.messages[0])
    return redirect("administration:user_list")


@staff_required
@require_POST
def admin_user_delete_view(request, pk: int):
    target = get_object_or_404(User, pk=pk)
    try:
        username = delete_user(request.user, target)
        messages.success(request, f"Account '{username}' deleted.")
    except ValidationError as exc:
        messages.error(request, exc.messages[0])
    return redirect("administration:user_list")


@staff_required
def staff_defaults_view(request):
    defaults_obj = SystemDefaults.get()
    if request.method == "POST":
        form = SystemDefaultsForm(request.POST, instance=defaults_obj)
        if form.is_valid():
            update_defaults(request.user, form.cleaned_data)
            messages.success(request, "System defaults updated for new accounts.")
            return redirect("administration:defaults")
    else:
        form = SystemDefaultsForm(instance=defaults_obj)
    return render(request, "administration/defaults_form.html", {"form": form})


@staff_required
def staff_category_list_view(request):
    categories = DefaultCategory.objects.all()
    return render(
        request,
        "administration/category_list.html",
        {"categories": categories},
    )


@staff_required
def staff_category_create_view(request):
    if request.method == "POST":
        form = DefaultCategoryForm(request.POST)
        if form.is_valid():
            try:
                add_default_category(
                    request.user,
                    name=form.cleaned_data["name"],
                    kind=form.cleaned_data["kind"],
                    is_essential=form.cleaned_data["is_essential"],
                )
                messages.success(request, "Default category added.")
                return redirect("administration:category_list")
            except ValidationError as exc:
                form.add_error(None, exc)
    else:
        form = DefaultCategoryForm()
    return render(
        request,
        "administration/category_form.html",
        {"form": form, "is_edit": False},
    )


@staff_required
def staff_category_edit_view(request, pk: int):
    cat = get_object_or_404(DefaultCategory, pk=pk)
    if request.method == "POST":
        form = DefaultCategoryForm(request.POST, instance=cat)
        if form.is_valid():
            try:
                update_default_category(
                    request.user,
                    cat,
                    name=form.cleaned_data["name"],
                    kind=form.cleaned_data["kind"],
                    is_essential=form.cleaned_data["is_essential"],
                )
                messages.success(request, "Default category updated.")
                return redirect("administration:category_list")
            except ValidationError as exc:
                form.add_error(None, exc)
    else:
        form = DefaultCategoryForm(instance=cat)
    return render(
        request,
        "administration/category_form.html",
        {"form": form, "is_edit": True, "category": cat},
    )


@staff_required
@require_POST
def staff_category_toggle_view(request, pk: int):
    cat = get_object_or_404(DefaultCategory, pk=pk)
    toggle_default_category(request.user, cat)
    state = "activated" if cat.is_active else "disabled"
    messages.success(request, f"Default category '{cat.name}' {state}.")
    return redirect("administration:category_list")


@staff_required
@require_POST
def staff_category_delete_view(request, pk: int):
    cat = get_object_or_404(DefaultCategory, pk=pk)
    name = cat.name
    delete_default_category(request.user, cat)
    messages.success(request, f"Default category '{name}' deleted.")
    return redirect("administration:category_list")


@staff_required
def staff_audit_list_view(request):
    logs_qs = AdminActionLog.objects.select_related("actor", "target_user")
    paginator = Paginator(logs_qs, 25)
    page_obj = paginator.get_page(request.GET.get("page"))
    return render(request, "administration/audit_list.html", {"page_obj": page_obj})


@login_required
@onboarding_required
def user_feedback_view(request):
    if request.method == "POST":
        form = UserFeedbackForm(request.POST)
        if form.is_valid():
            submit_feedback(
                request.user,
                category=form.cleaned_data["category"],
                subject=form.cleaned_data["subject"],
                message=form.cleaned_data["message"],
            )
            messages.success(request, "Thank you! Your feedback has been sent to the admin.")
            return redirect("feedback")
    else:
        form = UserFeedbackForm()

    feedback_list = UserFeedback.objects.filter(user=request.user).select_related("reviewed_by")[
        :20
    ]
    return render(
        request,
        "administration/user_feedback.html",
        {"form": form, "feedback_list": feedback_list},
    )


@staff_required
def admin_feedback_list_view(request):
    q = request.GET.get("q", "").strip()
    status_filter = request.GET.get("status", "all").strip()

    feedback_qs = UserFeedback.objects.select_related("user", "reviewed_by")
    if q:
        feedback_qs = feedback_qs.filter(
            Q(user__username__icontains=q)
            | Q(subject__icontains=q)
            | Q(message__icontains=q)
        )
    if status_filter in UserFeedback.Status.values:
        feedback_qs = feedback_qs.filter(status=status_filter)

    paginator = Paginator(feedback_qs, 20)
    page_obj = paginator.get_page(request.GET.get("page"))
    ctx = {
        "page_obj": page_obj,
        "q": q,
        "status_filter": status_filter,
        "status_choices": UserFeedback.Status.choices,
    }
    if request.headers.get("HX-Request") == "true":
        return render(request, "administration/partials/feedback_list.html", ctx)
    return render(request, "administration/feedback_list.html", ctx)


@staff_required
@require_POST
def admin_feedback_update_view(request, pk: int):
    fb = get_object_or_404(UserFeedback, pk=pk)
    form = FeedbackUpdateForm(request.POST, instance=fb)
    if form.is_valid():
        try:
            update_feedback_status(
                request.user,
                fb,
                status=form.cleaned_data["status"],
                admin_note=form.cleaned_data["admin_note"],
            )
            messages.success(request, f"Feedback #{fb.pk} updated.")
        except ValidationError as exc:
            messages.error(request, exc.messages[0])
    else:
        messages.error(request, "Please select a valid feedback status.")
    return redirect("administration:feedback_list")
