from functools import wraps

from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.views import redirect_to_login
from django.http import Http404


def _assert_staff(user, *, require_superuser: bool = False) -> None:
    if not (user.is_active and user.is_staff):
        raise Http404
    if require_superuser and not user.is_superuser:
        raise Http404


class StaffRequiredMixin(LoginRequiredMixin):
    """Require authenticated active staff user; return 404 to non-staff."""

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        _assert_staff(request.user, require_superuser=False)
        return super().dispatch(request, *args, **kwargs)


class SuperuserRequiredMixin(LoginRequiredMixin):
    """Require authenticated active superuser; return 404 to everyone else."""

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        _assert_staff(request.user, require_superuser=True)
        return super().dispatch(request, *args, **kwargs)


def staff_required(view_func):
    """Function-view decorator mirroring StaffRequiredMixin."""

    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())
        _assert_staff(request.user, require_superuser=False)
        return view_func(request, *args, **kwargs)

    return _wrapped


def superuser_required(view_func):
    """Function-view decorator mirroring SuperuserRequiredMixin."""

    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())
        _assert_staff(request.user, require_superuser=True)
        return view_func(request, *args, **kwargs)

    return _wrapped
