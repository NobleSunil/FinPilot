from django.contrib.auth import views as auth_views
from django.urls import path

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
        auth_views.LoginView.as_view(template_name="accounts/login.html"),
        name="login",
    ),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("onboarding/", onboarding_view, name="onboarding"),
    path("settings/", settings_view, name="settings"),
    path("password-change/", FinPilotPasswordChangeView.as_view(), name="password_change"),
]
