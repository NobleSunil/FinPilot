from django.contrib.auth import views as auth_views
from django.urls import path

from accounts.forms import FinPilotAuthenticationForm
from accounts.views import (
    FinPilotPasswordChangeView,
    landing_view,
    onboarding_view,
    register_view,
    settings_view,
)

urlpatterns = [
    path("", landing_view, name="landing"),
    path("register/", register_view, name="register"),
    path(
        "login/",
        auth_views.LoginView.as_view(
            template_name="accounts/login.html",
            authentication_form=FinPilotAuthenticationForm,
        ),
        name="login",
    ),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path(
        "password-reset/",
        auth_views.PasswordResetView.as_view(
            template_name="accounts/password_reset_form.html",
            email_template_name="accounts/password_reset_email.txt",
            subject_template_name="accounts/password_reset_subject.txt",
        ),
        name="password_reset",
    ),
    path(
        "password-reset/done/",
        auth_views.PasswordResetDoneView.as_view(
            template_name="accounts/password_reset_done.html",
        ),
        name="password_reset_done",
    ),
    path(
        "reset/<uidb64>/<token>/",
        auth_views.PasswordResetConfirmView.as_view(
            template_name="accounts/password_reset_confirm.html",
        ),
        name="password_reset_confirm",
    ),
    path(
        "reset/done/",
        auth_views.PasswordResetCompleteView.as_view(
            template_name="accounts/password_reset_complete.html",
        ),
        name="password_reset_complete",
    ),
    path("onboarding/", onboarding_view, name="onboarding"),
    path("settings/", settings_view, name="settings"),
    path("password-change/", FinPilotPasswordChangeView.as_view(), name="password_change"),
]
