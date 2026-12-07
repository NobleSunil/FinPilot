from decimal import Decimal

from django.shortcuts import render

from accounts.mixins import onboarding_required
from finance.services import get_dashboard_summary
from planning.calculators.allocation import allocate
from planning.insights import generate_insights
from planning.services import allocation_inputs, build_snapshot


@onboarding_required
def dashboard_view(request):
    summary = get_dashboard_summary(request.user)
    snap = build_snapshot(request.user, dash=summary)
    top_insights = generate_insights(snap)[:3]

    alloc_in = allocation_inputs(request.user)
    available_to_allocate = Decimal("0.00")
    allocation_is_deficit = False
    if alloc_in.income > Decimal("0.00"):
        alloc_res = allocate(alloc_in)
        allocation_is_deficit = alloc_res.is_deficit
        if not alloc_res.is_deficit:
            by_key = {ln.key: ln.amount for ln in alloc_res.lines}
            committed_and_wants = (
                by_key.get("essentials", Decimal("0.00"))
                + by_key.get("mandatory_emis", Decimal("0.00"))
                + by_key.get("wants", Decimal("0.00"))
            )
            available_to_allocate = max(Decimal("0.00"), alloc_in.income - committed_and_wants)

    return render(
        request,
        "dashboard/index.html",
        {
            "summary": summary,
            "top_insights": top_insights,
            "available_to_allocate": available_to_allocate,
            "allocation_is_deficit": allocation_is_deficit,
            "has_alloc_income": alloc_in.income > Decimal("0.00"),
        },
    )
