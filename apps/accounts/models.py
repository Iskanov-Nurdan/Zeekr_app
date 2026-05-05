from django.conf import settings
from django.db import models


class UserProfile(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="profile",
        verbose_name="Пользователь",
    )
    display_name = models.CharField(max_length=255, blank=True, verbose_name="Отображаемое имя")
    language = models.CharField(max_length=20, default="ru", verbose_name="Язык")
    country = models.CharField(max_length=120, blank=True, verbose_name="Страна")
    notifications_enabled = models.BooleanField(default=True, verbose_name="Уведомления включены")

    def __str__(self):
        return self.display_name or self.user.get_username()

    class Meta:
        verbose_name = "Профиль пользователя"
        verbose_name_plural = "Профили пользователей"
