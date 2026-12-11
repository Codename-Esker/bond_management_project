from django.contrib import admin

from .models import Loan


@admin.register(Loan)
class LoanAssignmentAdmin(admin.ModelAdmin):
    list_display = ("id", "customer", "name", "primary_owner", "secondary_owner")
    list_editable = ("primary_owner", "secondary_owner")
    list_select_related = ("customer", "primary_owner", "secondary_owner")
    fields = ("customer", "name", "primary_owner", "secondary_owner")
    readonly_fields = ("customer", "name")
    search_fields = ("customer__member_number", "customer__name")

    def has_module_permission(self, request):
        return request.user.is_superuser

    def has_view_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
