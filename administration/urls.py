from django.urls import path

from administration.views import (
    admin_feedback_list_view,
    admin_feedback_update_view,
    admin_user_delete_view,
    staff_audit_list_view,
    staff_category_create_view,
    staff_category_delete_view,
    staff_category_edit_view,
    staff_category_list_view,
    staff_category_toggle_view,
    staff_dashboard_view,
    staff_defaults_view,
    staff_user_list_view,
    staff_user_toggle_active_view,
    staff_user_toggle_staff_view,
)

app_name = "administration"

urlpatterns = [
    path("", staff_dashboard_view, name="dashboard"),
    path("users/", staff_user_list_view, name="user_list"),
    path(
        "users/<int:pk>/toggle-active/",
        staff_user_toggle_active_view,
        name="user_toggle_active",
    ),
    path(
        "users/<int:pk>/toggle-staff/",
        staff_user_toggle_staff_view,
        name="user_toggle_staff",
    ),
    path(
        "users/<int:pk>/delete/",
        admin_user_delete_view,
        name="user_delete",
    ),
    path("defaults/", staff_defaults_view, name="defaults"),
    path("categories/", staff_category_list_view, name="category_list"),
    path("categories/add/", staff_category_create_view, name="category_create"),
    path("categories/<int:pk>/edit/", staff_category_edit_view, name="category_edit"),
    path("categories/<int:pk>/toggle/", staff_category_toggle_view, name="category_toggle"),
    path("categories/<int:pk>/delete/", staff_category_delete_view, name="category_delete"),
    path("audit/", staff_audit_list_view, name="audit_list"),
    path("feedback/", admin_feedback_list_view, name="feedback_list"),
    path("feedback/<int:pk>/update/", admin_feedback_update_view, name="feedback_update"),
]
