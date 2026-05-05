from django.contrib import admin

from .models import UserProfile


@admin.register(UserProfile)
class UserProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "display_name", "language", "country", "notifications_enabled")
    list_filter = ("language", "notifications_enabled")
    search_fields = ("user__username", "display_name", "country")
    autocomplete_fields = ("user",)
