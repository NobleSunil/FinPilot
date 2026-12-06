from django.shortcuts import render

from accounts.mixins import onboarding_required


@onboarding_required
def dashboard_view(request):
    return render(request, "dashboard/index.html")
