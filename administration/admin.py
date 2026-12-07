from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.models import Group

from accounts.models import User
from administration.models import AdminActionLog, DefaultCategory, SystemDefaults, UserFeedback

# Privacy policy: NO personal financial or profile models (Transaction, Budget,
# RecurringItem, Category, Loan, Goal, Investment, FinancialProfile, AllocationPlan)
# are registered in Django admin. Administrators only manage accounts and platform defaults.

admin.site.site_header = "FinPilot Administration"
admin.site.site_title = "FinPilot Administration"
admin.site.index_title = "Account & Platform Operations"
admin.site.has_permission = (
    lambda request: bool(
        request.user.is_active and request.user.is_staff and request.user.is_superuser
    )
)

if admin.site.is_registered(Group):
    admin.site.unregister(Group)


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = ("username", "email", "is_active", "is_staff", "is_superuser", "last_login")
    list_filter = ("is_active", "is_staff", "is_superuser")
    search_fields = ("username", "email", "first_name", "last_name")
    ordering = ("-date_joined",)


@admin.register(AdminActionLog)
class AdminActionLogAdmin(admin.ModelAdmin):
    list_display = ("created_at", "actor", "action", "target_user", "detail")
    list_filter = ("action",)
    search_fields = ("actor__username", "target_user__username", "detail")
    readonly_fields = ("created_at", "actor", "action", "target_user", "detail")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(SystemDefaults)
class SystemDefaultsAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(DefaultCategory)
class DefaultCategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "kind", "is_essential", "is_active")
    list_filter = ("kind", "is_essential", "is_active")
    search_fields = ("name",)


@admin.register(UserFeedback)
class UserFeedbackAdmin(admin.ModelAdmin):
    list_display = ("created_at", "user", "category", "subject", "status", "reviewed_by")
    list_filter = ("status", "category")
    search_fields = ("user__username", "subject", "message")
    readonly_fields = ("user", "category", "subject", "message", "created_at", "updated_at")

    def has_add_permission(self, request):
        return False
