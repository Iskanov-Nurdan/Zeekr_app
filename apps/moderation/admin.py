from django.contrib import admin

from .models import DataIssueReport


@admin.register(DataIssueReport)
class DataIssueReportAdmin(admin.ModelAdmin):
    list_display = ("subject", "user", "resolved", "created_at")
    list_filter = ("resolved", "created_at")
    search_fields = ("subject", "description", "user__username")
    autocomplete_fields = ("user", "product", "ingredient", "brand")
    readonly_fields = ("created_at", "updated_at")
    fieldsets = (
        ("Сообщение", {"fields": ("user", "subject", "description", "photo")}),
        ("Связанные объекты", {"fields": ("product", "ingredient", "brand")}),
        ("Модерация", {"fields": ("resolved", "admin_comment", "created_at", "updated_at")}),
    )
