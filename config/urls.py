from django.conf import settings
from django.contrib import admin
from django.db import connection
from django.http import JsonResponse
from django.urls import include, path

from administration.views import user_feedback_view
from dashboard.views import dashboard_view


def healthz_view(request):
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except Exception:
        return JsonResponse({"status": "unavailable"}, status=503)
    return JsonResponse({"status": "ok"}, status=200)


urlpatterns = [
    path(settings.DJANGO_ADMIN_URL, admin.site.urls),
    path("healthz/", healthz_view, name="healthz"),
    path("", include("accounts.urls")),
    path("feedback/", user_feedback_view, name="feedback"),
    path("", include("finance.urls")),
    path("", include("planning.urls")),
    path(settings.ADMIN_URL, include("administration.urls")),
    path("dashboard/", dashboard_view, name="dashboard"),
]
