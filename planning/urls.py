from django.urls import path

from planning.views import (
    debt_compare_view,
    debt_list_view,
    loan_create_view,
    loan_delete_view,
    loan_detail_view,
    loan_edit_view,
    loan_emi_preview_view,
    loan_repay_view,
    loan_simulate_view,
)

urlpatterns = [
    path("debt/", debt_list_view, name="debt_list"),
    path("debt/add/", loan_create_view, name="loan_create"),
    path("debt/emi-preview/", loan_emi_preview_view, name="loan_emi_preview"),
    path("debt/compare/", debt_compare_view, name="debt_compare"),
    path("debt/<int:pk>/", loan_detail_view, name="debt_detail"),
    path("debt/<int:pk>/edit/", loan_edit_view, name="loan_edit"),
    path("debt/<int:pk>/delete/", loan_delete_view, name="loan_delete"),
    path("debt/<int:pk>/repay/", loan_repay_view, name="loan_repay"),
    path("debt/<int:pk>/simulate/", loan_simulate_view, name="loan_simulate"),
]
