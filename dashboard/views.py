from django.shortcuts import render

from accounts.mixins import onboarding_required
from finance.services import get_dashboard_summary


@onboarding_required
def dashboard_view(request):
    summary = get_dashboard_summary(request.user)
    return render(request, "dashboard/index.html", {"summary": summary})
