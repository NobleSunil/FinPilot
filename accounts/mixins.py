from functools import wraps

from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.shortcuts import redirect

from accounts.models import FinancialProfile


def _needs_onboarding(user) -> bool:
    if user.is_staff:
        return False
    profile, _ = FinancialProfile.objects.get_or_create(user=user)
    return not profile.onboarding_completed


def onboarding_required(view_func):
    """Require authentication and completed onboarding before accessing the view."""

    @login_required
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if _needs_onboarding(request.user):
            return redirect("onboarding")
        return view_func(request, *args, **kwargs)

    return _wrapped


class OnboardingRequiredMixin(LoginRequiredMixin):
    """CBV mixin enforcing login and completed onboarding."""

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        if _needs_onboarding(request.user):
            return redirect("onboarding")
        return super().dispatch(request, *args, **kwargs)
