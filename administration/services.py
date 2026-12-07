from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count, Q
from django.db.models.functions import TruncMonth
from django.utils import timezone

from accounts.models import FinancialProfile
from accounts.validators import SYSTEM_DEFAULT_PROFILE_FIELDS
from administration.models import AdminActionLog, DefaultCategory, SystemDefaults, UserFeedback
from finance.models import Goal, Investment, Loan, Transaction

User = get_user_model()


def log_action(actor, action: str, target=None, detail: str = "") -> AdminActionLog:
    """Create a sanitized administrative audit log entry (no financial data or secrets)."""
    return AdminActionLog.objects.create(
        actor=actor if (actor and getattr(actor, "is_authenticated", False)) else None,
        action=action,
        target_user=target,
        detail=(detail or "")[:200],
    )


def _shift_month(year: int, month: int, delta: int) -> tuple[int, int]:
    total = year * 12 + (month - 1) + delta
    return total // 12, (total % 12) + 1


def platform_stats(now=None) -> dict:
    """Aggregate platform user counts, activity counts, and 6-month signups (zero amounts)."""
    now = now or timezone.now()
    cutoff_7d = now - timedelta(days=7)
    cutoff_30d = now - timedelta(days=30)

    user_agg = User.objects.aggregate(
        total_users=Count("id"),
        active_users=Count("id", filter=Q(is_active=True)),
        inactive_users=Count("id", filter=Q(is_active=False)),
        staff_count=Count("id", filter=Q(is_staff=True)),
        new_users_7d=Count("id", filter=Q(date_joined__gte=cutoff_7d)),
        new_users_30d=Count("id", filter=Q(date_joined__gte=cutoff_30d)),
        active_30d_users=Count("id", filter=Q(last_login__gte=cutoff_30d)),
    )
    onboarded_users = FinancialProfile.objects.filter(onboarding_completed=True).count()

    local_today = timezone.localdate(now) if timezone.is_aware(now) else now.date()
    start_year, start_month = _shift_month(local_today.year, local_today.month, -5)
    window_start = timezone.make_aware(
        timezone.datetime(start_year, start_month, 1),
        timezone.get_current_timezone(),
    )

    signup_rows = (
        User.objects.filter(date_joined__gte=window_start)
        .annotate(m=TruncMonth("date_joined"))
        .values("m")
        .annotate(total=Count("id"))
    )
    signup_map = {
        (row["m"].year, row["m"].month): row["total"]
        for row in signup_rows
        if row["m"] is not None
    }
    labels = []
    values = []
    for offset in range(-5, 1):
        y, m = _shift_month(local_today.year, local_today.month, offset)
        labels.append(date(y, m, 1).strftime("%b %Y"))
        values.append(signup_map.get((y, m), 0))

    return {
        **user_agg,
        "onboarded_users": onboarded_users,
        "transactions_count": Transaction.objects.count(),
        "loans_count": Loan.objects.count(),
        "goals_count": Goal.objects.count(),
        "investments_count": Investment.objects.count(),
        "new_feedback_count": UserFeedback.objects.filter(status=UserFeedback.Status.NEW).count(),
        "total_feedback_count": UserFeedback.objects.count(),
        "signups_6m": {"labels": labels, "values": values},
    }


def _require_active_staff(actor) -> None:
    is_valid = (
        actor
        and getattr(actor, "is_authenticated", False)
        and actor.is_active
        and actor.is_staff
    )
    if not is_valid:
        raise ValidationError("Active staff permission required.")


def set_user_active(actor, target, active: bool) -> None:
    """Activate or deactivate a user atomically with guardrails and audit logging."""
    _require_active_staff(actor)
    if actor.pk == target.pk:
        raise ValidationError("You cannot change your own active status.")
    if not actor.is_superuser and (target.is_superuser or target.is_staff):
        raise ValidationError("Only superusers can modify staff or superuser accounts.")
    if not active and target.is_superuser:
        other_active_supers = (
            User.objects.filter(is_superuser=True, is_active=True)
            .exclude(pk=target.pk)
            .exists()
        )
        if not other_active_supers:
            raise ValidationError("Cannot deactivate the last active superuser.")

    with transaction.atomic():
        target.is_active = bool(active)
        target.save(update_fields=["is_active"])
        action = (
            AdminActionLog.Action.USER_ACTIVATED
            if active
            else AdminActionLog.Action.USER_DEACTIVATED
        )
        log_action(actor, action, target=target, detail=target.username)


def set_staff(actor, target, value: bool) -> None:
    """Grant or revoke staff status (superusers only) atomically with audit logging."""
    _require_active_staff(actor)
    if not actor.is_superuser:
        raise ValidationError("Only superusers can grant or revoke staff status.")
    if actor.pk == target.pk:
        raise ValidationError("You cannot change your own staff status.")
    if target.is_superuser:
        raise ValidationError(
            "Superuser status cannot be modified here; use Django admin or createsuperuser."
        )

    with transaction.atomic():
        target.is_staff = bool(value)
        target.save(update_fields=["is_staff"])
        log_action(
            actor,
            AdminActionLog.Action.STAFF_GRANTED if value else AdminActionLog.Action.STAFF_REVOKED,
            target=target,
            detail=target.username,
        )


def delete_user(actor, target) -> str:
    """Permanently delete a user account atomically with guardrails and audit logging."""
    _require_active_staff(actor)
    if actor.pk == target.pk:
        raise ValidationError("You cannot delete your own account.")
    if not actor.is_superuser and (target.is_superuser or target.is_staff):
        raise ValidationError("Only superusers can delete admin or superuser accounts.")
    if target.is_superuser:
        other_active_supers = (
            User.objects.filter(is_superuser=True, is_active=True)
            .exclude(pk=target.pk)
            .exists()
        )
        if not other_active_supers:
            raise ValidationError("Cannot delete the last active superuser.")

    username = target.username
    with transaction.atomic():
        target.delete()
        log_action(actor, AdminActionLog.Action.USER_DELETED, target=None, detail=username)
    return username


def update_defaults(actor, form_data: dict) -> SystemDefaults:
    """Update SystemDefaults singleton fields and log changed field names."""
    _require_active_staff(actor)
    with transaction.atomic():
        defaults_obj = SystemDefaults.get()
        changed = []
        for field in SYSTEM_DEFAULT_PROFILE_FIELDS:
            if field in form_data:
                new_val = form_data[field]
                if getattr(defaults_obj, field) != new_val:
                    setattr(defaults_obj, field, new_val)
                    changed.append(field)
        defaults_obj.full_clean()
        defaults_obj.save()
        log_action(
            actor,
            AdminActionLog.Action.DEFAULTS_UPDATED,
            detail=", ".join(changed) if changed else "no changes",
        )
        return defaults_obj


def add_default_category(actor, *, name: str, kind: str, is_essential: bool) -> DefaultCategory:
    """Create a DefaultCategory row and record an audit log entry."""
    _require_active_staff(actor)
    with transaction.atomic():
        cat = DefaultCategory(
            name=name.strip(),
            kind=kind,
            is_essential=bool(is_essential) if kind == DefaultCategory.Kind.EXPENSE else False,
            is_active=True,
        )
        cat.full_clean()
        cat.save()
        log_action(
            actor,
            AdminActionLog.Action.CATEGORY_ADDED,
            detail=f"{cat.name} ({cat.kind})",
        )
        return cat


def update_default_category(
    actor, cat: DefaultCategory, *, name: str, kind: str, is_essential: bool
) -> DefaultCategory:
    """Edit a DefaultCategory row without touching any user's existing categories."""
    _require_active_staff(actor)
    with transaction.atomic():
        cat.name = name.strip()
        cat.kind = kind
        cat.is_essential = bool(is_essential) if kind == DefaultCategory.Kind.EXPENSE else False
        cat.full_clean()
        cat.save()
        log_action(
            actor,
            AdminActionLog.Action.CATEGORY_UPDATED,
            detail=f"{cat.name} ({cat.kind})",
        )
        return cat


def toggle_default_category(actor, cat: DefaultCategory) -> DefaultCategory:
    """Toggle DefaultCategory.is_active without touching existing user categories."""
    _require_active_staff(actor)
    with transaction.atomic():
        cat.is_active = not cat.is_active
        cat.save(update_fields=["is_active"])
        state = "active" if cat.is_active else "inactive"
        log_action(
            actor,
            AdminActionLog.Action.CATEGORY_TOGGLED,
            detail=f"{cat.name} ({cat.kind}) -> {state}",
        )
        return cat


def delete_default_category(actor, cat: DefaultCategory) -> None:
    """Delete a DefaultCategory template row without modifying existing user categories."""
    _require_active_staff(actor)
    with transaction.atomic():
        detail = f"{cat.name} ({cat.kind})"
        cat.delete()
        log_action(
            actor,
            AdminActionLog.Action.CATEGORY_DELETED,
            detail=detail,
        )


def submit_feedback(user, *, category: str, subject: str, message: str) -> UserFeedback:
    """Record a user-submitted feedback item."""
    fb = UserFeedback(
        user=user,
        category=category,
        subject=(subject or "").strip(),
        message=(message or "").strip(),
    )
    fb.full_clean()
    fb.save()
    return fb


def update_feedback_status(
    actor, feedback: UserFeedback, *, status: str, admin_note: str = ""
) -> UserFeedback:
    """Update a feedback status/note atomically with an audit log entry."""
    _require_active_staff(actor)
    if status not in UserFeedback.Status.values:
        raise ValidationError("Invalid feedback status.")
    with transaction.atomic():
        feedback.status = status
        feedback.admin_note = (admin_note or "").strip()[:500]
        feedback.reviewed_by = actor
        feedback.full_clean()
        feedback.save(update_fields=["status", "admin_note", "reviewed_by", "updated_at"])
        log_action(
            actor,
            AdminActionLog.Action.FEEDBACK_UPDATED,
            target=feedback.user,
            detail=f"#{feedback.pk}: {feedback.status}",
        )
        return feedback
