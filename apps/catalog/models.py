from decimal import Decimal

from django.core.exceptions import ValidationError
from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.urls import reverse
from django.utils.text import slugify

from .constants import (
    BOYCOTT_CHOICES,
    BOYCOTT_NONE,
    CHECK_TYPE_CHOICES,
    ORIGIN_CHOICES,
    ORIGIN_UNKNOWN,
    PRODUCT_CATEGORY_CHOICES,
    SOURCE_CHOICES,
    SOURCE_EXTERNAL,
    STATUS_CHOICES,
    UNKNOWN,
)
from .managers import BrandQuerySet, IngredientQuerySet, ProductQuerySet


class TimeStampedModel(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class Ingredient(TimeStampedModel):
    name = models.CharField(max_length=255, unique=True, verbose_name="Название")
    slug = models.SlugField(max_length=255, unique=True, blank=True, verbose_name="Slug")
    aliases = models.TextField(blank=True, verbose_name="Алиасы")
    category = models.CharField(max_length=100, blank=True, verbose_name="Категория")
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=UNKNOWN, verbose_name="Статус")
    description = models.TextField(blank=True, verbose_name="Описание")
    origin = models.CharField(max_length=20, choices=ORIGIN_CHOICES, default=ORIGIN_UNKNOWN, verbose_name="Происхождение")
    reason = models.TextField(blank=True, verbose_name="Причина")
    possible_risks = models.TextField(blank=True, verbose_name="Возможные риски")
    typical_usage = models.TextField(blank=True, verbose_name="Типичное применение")
    confidence_score = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[MinValueValidator(0), MaxValueValidator(100)],
        verbose_name="Уровень уверенности",
    )
    source_type = models.CharField(max_length=20, choices=SOURCE_CHOICES, default=SOURCE_EXTERNAL, verbose_name="Тип источника")
    source_name = models.CharField(max_length=255, blank=True, verbose_name="Название источника")

    objects = IngredientQuerySet.as_manager()

    class Meta:
        ordering = ["name"]
        verbose_name = "Ингредиент"
        verbose_name_plural = "Ингредиенты"

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("catalog:ingredient_detail", args=[self.slug])


class Brand(TimeStampedModel):
    name = models.CharField(max_length=255, unique=True, verbose_name="Название")
    slug = models.SlugField(max_length=255, unique=True, blank=True, verbose_name="Slug")
    logo = models.ImageField(upload_to="brands/logos/", blank=True, null=True, verbose_name="Логотип")
    country = models.CharField(max_length=120, blank=True, verbose_name="Страна")
    description = models.TextField(blank=True, verbose_name="Описание")
    website = models.URLField(blank=True, verbose_name="Сайт")
    boycott_status = models.CharField(max_length=20, choices=BOYCOTT_CHOICES, default=BOYCOTT_NONE, verbose_name="Статус бойкота")
    boycott_reason = models.TextField(blank=True, verbose_name="Причина бойкота")
    categories = models.CharField(max_length=255, blank=True, verbose_name="Категории")
    source_name = models.CharField(max_length=255, blank=True, verbose_name="Название источника")

    objects = BrandQuerySet.as_manager()

    class Meta:
        ordering = ["name"]
        verbose_name = "Бренд"
        verbose_name_plural = "Бренды"

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("catalog:brand_detail", args=[self.slug])


class Product(TimeStampedModel):
    name = models.CharField(max_length=255, verbose_name="Название")
    slug = models.SlugField(max_length=255, unique=True, blank=True, verbose_name="Slug")
    brand = models.ForeignKey(Brand, on_delete=models.SET_NULL, related_name="products", null=True, blank=True, verbose_name="Бренд")
    category = models.CharField(max_length=50, choices=PRODUCT_CATEGORY_CHOICES, default="other", verbose_name="Категория")
    image = models.ImageField(upload_to="products/images/", blank=True, null=True, verbose_name="Изображение")
    barcode = models.CharField(max_length=64, blank=True, db_index=True, verbose_name="Штрихкод")
    country = models.CharField(max_length=120, blank=True, verbose_name="Страна")
    description = models.TextField(blank=True, verbose_name="Описание")
    full_ingredients_text = models.TextField(blank=True, verbose_name="Полный текст состава")
    halal_status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=UNKNOWN, verbose_name="Халяль-статус")
    status_reason = models.TextField(blank=True, verbose_name="Причина статуса")
    confidence_score = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[MinValueValidator(0), MaxValueValidator(100)],
        verbose_name="Уровень уверенности",
    )
    updated_from_source_at = models.DateTimeField(null=True, blank=True, verbose_name="Обновлено из источника")
    source_name = models.CharField(max_length=255, blank=True, verbose_name="Название источника")
    source_url = models.URLField(blank=True, verbose_name="Ссылка на источник")
    ingredients = models.ManyToManyField(Ingredient, through="ProductIngredient", related_name="products", verbose_name="Ингредиенты")

    objects = ProductQuerySet.as_manager()

    class Meta:
        ordering = ["name"]
        verbose_name = "Товар"
        verbose_name_plural = "Товары"
        constraints = [
            models.UniqueConstraint(fields=["name", "brand"], name="unique_product_per_brand"),
        ]

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            base_slug = slugify(self.name) or "product"
            slug = base_slug
            counter = 1
            while Product.objects.exclude(pk=self.pk).filter(slug=slug).exists():
                counter += 1
                slug = f"{base_slug}-{counter}"
            self.slug = slug
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("catalog:product_detail", args=[self.slug])


class ProductIngredient(TimeStampedModel):
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="product_ingredients", verbose_name="Товар")
    ingredient = models.ForeignKey(Ingredient, on_delete=models.CASCADE, related_name="ingredient_products", verbose_name="Ингредиент")
    raw_name = models.CharField(max_length=255, blank=True, verbose_name="Исходное название")
    position = models.PositiveIntegerField(default=0, verbose_name="Позиция")
    status_at_analysis = models.CharField(max_length=20, choices=STATUS_CHOICES, default=UNKNOWN, verbose_name="Статус на момент анализа")
    notes = models.TextField(blank=True, verbose_name="Заметки")

    class Meta:
        ordering = ["position", "id"]
        verbose_name = "Ингредиент товара"
        verbose_name_plural = "Ингредиенты товаров"
        unique_together = ("product", "ingredient", "position")

    def __str__(self):
        return f"{self.product} -> {self.ingredient}"


class ProductAlternative(TimeStampedModel):
    source_product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="alternatives", verbose_name="Исходный товар")
    alternative_product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="alternative_for", verbose_name="Альтернативный товар")
    note = models.CharField(max_length=255, blank=True, verbose_name="Примечание")

    class Meta:
        verbose_name = "Альтернатива товару"
        verbose_name_plural = "Альтернативы товаров"
        unique_together = ("source_product", "alternative_product")


class ExternalProductCache(TimeStampedModel):
    external_id = models.CharField(max_length=255, unique=True, verbose_name="Внешний ID")
    query = models.CharField(max_length=255, db_index=True, verbose_name="Поисковый запрос")
    provider = models.CharField(max_length=120, verbose_name="Провайдер")
    payload = models.JSONField(default=dict, blank=True, verbose_name="Сырые данные")
    normalized_name = models.CharField(max_length=255, blank=True, verbose_name="Нормализованное название")
    last_synced_at = models.DateTimeField(auto_now=True, verbose_name="Последняя синхронизация")
    product = models.ForeignKey(Product, on_delete=models.SET_NULL, null=True, blank=True, related_name="external_caches", verbose_name="Товар")

    class Meta:
        ordering = ["-last_synced_at"]
        verbose_name = "Кеш внешнего товара"
        verbose_name_plural = "Кеш внешних товаров"
        indexes = [
            models.Index(fields=["query", "provider"]),
            models.Index(fields=["last_synced_at"]),
        ]


class ProductCheckRequest(TimeStampedModel):
    PROCESSING_PENDING = "pending"
    PROCESSING_STARTED = "started"
    PROCESSING_COMPLETED = "completed"
    PROCESSING_FAILED = "failed"
    PROCESSING_STATUS_CHOICES = [
        (PROCESSING_PENDING, "Pending"),
        (PROCESSING_STARTED, "Started"),
        (PROCESSING_COMPLETED, "Completed"),
        (PROCESSING_FAILED, "Failed"),
    ]

    title = models.CharField(max_length=255, blank=True, verbose_name="Название")
    country = models.CharField(max_length=120, blank=True, verbose_name="Страна")
    image = models.ImageField(upload_to="ocr/uploads/", verbose_name="Изображение")
    processing_status = models.CharField(
        max_length=20,
        choices=PROCESSING_STATUS_CHOICES,
        default=PROCESSING_PENDING,
        db_index=True,
        verbose_name="Статус обработки",
    )
    celery_task_id = models.CharField(max_length=255, blank=True, verbose_name="Celery Task ID")
    raw_ocr_text = models.TextField(blank=True, verbose_name="Исходный OCR-текст")
    cleaned_ingredients_text = models.TextField(blank=True, verbose_name="Очищенный текст ингредиентов")
    final_status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=UNKNOWN, verbose_name="Финальный статус")
    final_reason = models.TextField(blank=True, verbose_name="Финальная причина")
    confidence_score = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[MinValueValidator(0), MaxValueValidator(100)],
        verbose_name="Уровень уверенности",
    )
    ai_summary = models.TextField(blank=True, verbose_name="Краткий AI-анализ")
    ai_analysis_json = models.JSONField(default=dict, blank=True, verbose_name="Структурированный AI-анализ")
    source_name = models.CharField(max_length=255, default="user_upload", verbose_name="Название источника")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="ocr_requests",
        verbose_name="Кем создано",
    )
    product = models.ForeignKey(Product, on_delete=models.SET_NULL, null=True, blank=True, related_name="ocr_requests", verbose_name="Связанный товар")

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Запрос на OCR-проверку"
        verbose_name_plural = "Запросы на OCR-проверку"

    def __str__(self):
        return self.title or f"OCR request {self.pk}"

    def get_absolute_url(self):
        return reverse("catalog:ocr_detail", args=[self.pk])

    @property
    def is_completed(self):
        return self.processing_status == self.PROCESSING_COMPLETED


class OCRIngredientResult(TimeStampedModel):
    request = models.ForeignKey(ProductCheckRequest, on_delete=models.CASCADE, related_name="ingredient_results", verbose_name="OCR-запрос")
    ingredient = models.ForeignKey(Ingredient, on_delete=models.SET_NULL, null=True, blank=True, related_name="ocr_hits", verbose_name="Ингредиент")
    raw_name = models.CharField(max_length=255, verbose_name="Исходное название")
    normalized_name = models.CharField(max_length=255, blank=True, verbose_name="Нормализованное название")
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=UNKNOWN, verbose_name="Статус")
    reason = models.TextField(blank=True, verbose_name="Причина")
    confidence_score = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[MinValueValidator(0), MaxValueValidator(100)],
        verbose_name="Уровень уверенности",
    )

    class Meta:
        ordering = ["id"]
        verbose_name = "Результат OCR по ингредиенту"
        verbose_name_plural = "Результаты OCR по ингредиентам"


class SearchHistory(TimeStampedModel):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="search_history", verbose_name="Пользователь")
    check_type = models.CharField(max_length=20, choices=CHECK_TYPE_CHOICES, verbose_name="Тип проверки")
    query = models.CharField(max_length=255, verbose_name="Запрос")
    result_status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=UNKNOWN, verbose_name="Статус результата")
    product = models.ForeignKey(Product, on_delete=models.SET_NULL, null=True, blank=True, related_name="history_entries", verbose_name="Товар")
    ingredient = models.ForeignKey(Ingredient, on_delete=models.SET_NULL, null=True, blank=True, related_name="history_entries", verbose_name="Ингредиент")
    brand = models.ForeignKey(Brand, on_delete=models.SET_NULL, null=True, blank=True, related_name="history_entries", verbose_name="Бренд")
    ocr_request = models.ForeignKey(
        ProductCheckRequest,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="history_entries",
        verbose_name="OCR-запрос",
    )

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "История поиска"
        verbose_name_plural = "История поиска"
        indexes = [
            models.Index(fields=["user", "-created_at"]),
            models.Index(fields=["check_type", "query"]),
        ]


class FavoriteItem(TimeStampedModel):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="favorite_items", verbose_name="Пользователь")
    product = models.ForeignKey(Product, on_delete=models.CASCADE, null=True, blank=True, related_name="favorites", verbose_name="Товар")
    ingredient = models.ForeignKey(Ingredient, on_delete=models.CASCADE, null=True, blank=True, related_name="favorites", verbose_name="Ингредиент")
    brand = models.ForeignKey(Brand, on_delete=models.CASCADE, null=True, blank=True, related_name="favorites", verbose_name="Бренд")
    ocr_request = models.ForeignKey(
        ProductCheckRequest,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="favorites",
        verbose_name="OCR-запрос",
    )

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Избранное"
        verbose_name_plural = "Избранное"
        constraints = [
            models.CheckConstraint(
                condition=(
                    (
                        models.Q(product__isnull=False)
                        & models.Q(ingredient__isnull=True)
                        & models.Q(brand__isnull=True)
                        & models.Q(ocr_request__isnull=True)
                    )
                    | (
                        models.Q(product__isnull=True)
                        & models.Q(ingredient__isnull=False)
                        & models.Q(brand__isnull=True)
                        & models.Q(ocr_request__isnull=True)
                    )
                    | (
                        models.Q(product__isnull=True)
                        & models.Q(ingredient__isnull=True)
                        & models.Q(brand__isnull=False)
                        & models.Q(ocr_request__isnull=True)
                    )
                    | (
                        models.Q(product__isnull=True)
                        & models.Q(ingredient__isnull=True)
                        & models.Q(brand__isnull=True)
                        & models.Q(ocr_request__isnull=False)
                    )
                ),
                name="favorite_exactly_one_target",
            ),
            models.UniqueConstraint(
                fields=["user", "product"],
                condition=models.Q(product__isnull=False),
                name="unique_favorite_product_per_user",
            ),
            models.UniqueConstraint(
                fields=["user", "ingredient"],
                condition=models.Q(ingredient__isnull=False),
                name="unique_favorite_ingredient_per_user",
            ),
            models.UniqueConstraint(
                fields=["user", "brand"],
                condition=models.Q(brand__isnull=False),
                name="unique_favorite_brand_per_user",
            ),
            models.UniqueConstraint(
                fields=["user", "ocr_request"],
                condition=models.Q(ocr_request__isnull=False),
                name="unique_favorite_ocr_request_per_user",
            ),
        ]

    @property
    def target(self):
        return self.product or self.ingredient or self.brand or self.ocr_request

    def clean(self):
        selected = [bool(self.product_id), bool(self.ingredient_id), bool(self.brand_id), bool(self.ocr_request_id)]
        if sum(selected) != 1:
            raise ValidationError("Favorite item must point to exactly one target.")
