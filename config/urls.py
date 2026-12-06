from django.contrib import admin
from django.urls import include, path

from dashboard.views import dashboard_view

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", include("accounts.urls")),
    path("", include("finance.urls")),
    path("", include("planning.urls")),
    path("dashboard/", dashboard_view, name="dashboard"),
]
