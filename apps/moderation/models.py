from django.conf import settings
from django.db import models

from apps.catalog.models import Brand, Ingredient, Product


class DataIssueReport(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="reports",
        verbose_name="Пользователь",
    )
    subject = models.CharField(max_length=255, verbose_name="Тема")
    description = models.TextField(verbose_name="Описание")
    photo = models.ImageField(upload_to="reports/", blank=True, null=True, verbose_name="Фото")
    product = models.ForeignKey(
        Product,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reports",
        verbose_name="Товар",
    )
    ingredient = models.ForeignKey(
        Ingredient,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reports",
        verbose_name="Ингредиент",
    )
    brand = models.ForeignKey(
        Brand,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reports",
        verbose_name="Бренд",
    )
    resolved = models.BooleanField(default=False, verbose_name="Решено")
    admin_comment = models.TextField(blank=True, verbose_name="Комментарий администратора")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="Создано")
    updated_at = models.DateTimeField(auto_now=True, verbose_name="Обновлено")

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Сообщение о проблеме"
        verbose_name_plural = "Сообщения о проблемах"

    def __str__(self):
        return self.subject
