from django.contrib import admin, messages
from django.urls import reverse
from django.utils.html import format_html

from .models import (
    Brand,
    ExternalProductCache,
    FavoriteItem,
    Ingredient,
    OCRIngredientResult,
    Product,
    ProductAlternative,
    ProductCheckRequest,
    ProductIngredient,
    SearchHistory,
)
from .services import ProductAnalyzerService


analyzer_service = ProductAnalyzerService()


class ProductIngredientInline(admin.TabularInline):
    model = ProductIngredient
    extra = 0
    autocomplete_fields = ("ingredient",)
    fields = ("ingredient", "raw_name", "position", "status_at_analysis", "notes")
    ordering = ("position", "id")


@admin.register(Ingredient)
class IngredientAdmin(admin.ModelAdmin):
    list_display = ("name", "status_badge", "origin", "confidence_score", "source_name", "frontend_link")
    list_filter = ("status", "origin", "source_type")
    search_fields = ("name", "aliases", "description")
    prepopulated_fields = {"slug": ("name",)}
    readonly_fields = ("frontend_link",)
    fieldsets = (
        ("Основное", {"fields": ("name", "slug", "aliases", "category", "status", "confidence_score")}),
        ("Пояснение", {"fields": ("origin", "description", "reason", "possible_risks", "typical_usage")}),
        ("Источник", {"fields": ("source_type", "source_name", "frontend_link")}),
    )

    @admin.display(description="Статус")
    def status_badge(self, obj):
        palette = {
            "halal": "#138a5a",
            "haram": "#c24136",
            "doubtful": "#d08a10",
            "unknown": "#6b7280",
        }
        color = palette.get(obj.status, "#6b7280")
        return format_html(
            '<span style="padding:4px 10px;border-radius:999px;background:{}22;color:{};font-weight:700;">{}</span>',
            color,
            color,
            obj.get_status_display(),
        )

    @admin.display(description="Сайт")
    def frontend_link(self, obj):
        if not obj.pk:
            return "Сначала сохраните"
        return format_html('<a href="{}" target="_blank">Открыть страницу ингредиента</a>', obj.get_absolute_url())


@admin.register(Brand)
class BrandAdmin(admin.ModelAdmin):
    list_display = ("name", "country", "boycott_badge", "source_name", "frontend_link")
    list_filter = ("boycott_status", "country")
    search_fields = ("name", "country", "description")
    prepopulated_fields = {"slug": ("name",)}
    readonly_fields = ("frontend_link",)
    fieldsets = (
        ("Основное", {"fields": ("name", "slug", "logo", "country", "website")}),
        ("Статус бренда", {"fields": ("boycott_status", "boycott_reason", "categories")}),
        ("Описание", {"fields": ("description",)}),
        ("Источник", {"fields": ("source_name", "frontend_link")}),
    )

    @admin.display(description="Бойкот")
    def boycott_badge(self, obj):
        palette = {
            "active": "#c24136",
            "review": "#d08a10",
            "none": "#138a5a",
        }
        color = palette.get(obj.boycott_status, "#6b7280")
        return format_html(
            '<span style="padding:4px 10px;border-radius:999px;background:{}22;color:{};font-weight:700;">{}</span>',
            color,
            color,
            obj.get_boycott_status_display(),
        )

    @admin.display(description="Сайт")
    def frontend_link(self, obj):
        if not obj.pk:
            return "Сначала сохраните"
        return format_html('<a href="{}" target="_blank">Открыть страницу бренда</a>', obj.get_absolute_url())


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "brand",
        "category",
        "status_badge",
        "confidence_score",
        "updated_from_source_at",
        "frontend_link",
    )
    list_filter = ("category", "halal_status", "country")
    search_fields = ("name", "barcode", "brand__name", "full_ingredients_text")
    prepopulated_fields = {"slug": ("name",)}
    inlines = [ProductIngredientInline]
    autocomplete_fields = ("brand",)
    readonly_fields = ("frontend_link", "updated_from_source_at", "source_name", "source_url")
    fieldsets = (
        ("Основное", {"fields": ("name", "slug", "brand", "category", "image")}),
        ("Данные о товаре", {"fields": ("barcode", "country", "description")}),
        ("Состав и анализ", {"fields": ("full_ingredients_text", "halal_status", "status_reason", "confidence_score")}),
        ("Источник и публикация", {"fields": ("updated_from_source_at", "source_name", "source_url", "frontend_link")}),
    )
    actions = ("reanalyze_products",)

    @admin.display(description="Статус")
    def status_badge(self, obj):
        palette = {
            "halal": "#138a5a",
            "haram": "#c24136",
            "doubtful": "#d08a10",
            "unknown": "#6b7280",
        }
        color = palette.get(obj.halal_status, "#6b7280")
        return format_html(
            '<span style="padding:4px 10px;border-radius:999px;background:{}22;color:{};font-weight:700;">{}</span>',
            color,
            color,
            obj.get_halal_status_display(),
        )

    @admin.display(description="Сайт")
    def frontend_link(self, obj):
        if not obj.pk:
            return "Сначала сохраните"
        return format_html('<a href="{}" target="_blank">Открыть страницу товара</a>', obj.get_absolute_url())

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if obj.full_ingredients_text:
            analyzer_service.analyze_product(obj)
            self.message_user(
                request,
                "Товар сохранен и повторно проанализирован.",
                level=messages.SUCCESS,
            )

    @admin.action(description="Повторно проанализировать выбранные товары")
    def reanalyze_products(self, request, queryset):
        processed = 0
        for product in queryset:
            if product.full_ingredients_text:
                analyzer_service.analyze_product(product)
                processed += 1
        self.message_user(request, f"Повторно проанализировано товаров: {processed}.", level=messages.SUCCESS)


@admin.register(ProductCheckRequest)
class ProductCheckRequestAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "title",
        "country",
        "processing_status",
        "status_badge",
        "confidence_score",
        "created_by",
        "created_at",
        "frontend_link",
    )
    list_filter = ("processing_status", "final_status", "country")
    search_fields = ("title", "raw_ocr_text", "cleaned_ingredients_text")
    readonly_fields = (
        "created_by",
        "product",
        "processing_status",
        "celery_task_id",
        "raw_ocr_text",
        "cleaned_ingredients_text",
        "final_status",
        "final_reason",
        "confidence_score",
        "ai_summary",
        "ai_analysis_json",
        "frontend_link",
    )
    fieldsets = (
        ("Загруженный файл", {"fields": ("title", "country", "image", "created_by", "product")}),
        ("Задача", {"fields": ("processing_status", "celery_task_id")}),
        ("Результат OCR", {"fields": ("raw_ocr_text", "cleaned_ingredients_text")}),
        (
            "Анализ",
            {"fields": ("final_status", "final_reason", "confidence_score", "ai_summary", "ai_analysis_json", "frontend_link")},
        ),
    )

    @admin.display(description="Статус")
    def status_badge(self, obj):
        palette = {
            "halal": "#138a5a",
            "haram": "#c24136",
            "doubtful": "#d08a10",
            "unknown": "#6b7280",
        }
        color = palette.get(obj.final_status, "#6b7280")
        return format_html(
            '<span style="padding:4px 10px;border-radius:999px;background:{}22;color:{};font-weight:700;">{}</span>',
            color,
            color,
            obj.get_final_status_display(),
        )

    @admin.display(description="Сайт")
    def frontend_link(self, obj):
        if not obj.pk:
            return "Сначала сохраните"
        return format_html('<a href="{}" target="_blank">Открыть страницу OCR-результата</a>', obj.get_absolute_url())


@admin.register(ProductIngredient)
class ProductIngredientAdmin(admin.ModelAdmin):
    list_display = ("product", "ingredient", "position", "status_at_analysis")
    list_filter = ("status_at_analysis",)
    search_fields = ("product__name", "ingredient__name", "raw_name")
    autocomplete_fields = ("product", "ingredient")


@admin.register(ProductAlternative)
class ProductAlternativeAdmin(admin.ModelAdmin):
    list_display = ("source_product", "alternative_product", "note")
    search_fields = ("source_product__name", "alternative_product__name", "note")
    autocomplete_fields = ("source_product", "alternative_product")


@admin.register(ExternalProductCache)
class ExternalProductCacheAdmin(admin.ModelAdmin):
    list_display = ("provider", "query", "normalized_name", "last_synced_at", "product")
    list_filter = ("provider",)
    search_fields = ("query", "external_id", "normalized_name")
    autocomplete_fields = ("product",)
    readonly_fields = ("last_synced_at",)


@admin.register(OCRIngredientResult)
class OCRIngredientResultAdmin(admin.ModelAdmin):
    list_display = ("request", "raw_name", "status", "confidence_score")
    list_filter = ("status",)
    search_fields = ("raw_name", "normalized_name", "reason")
    autocomplete_fields = ("request", "ingredient")


@admin.register(SearchHistory)
class SearchHistoryAdmin(admin.ModelAdmin):
    list_display = ("user", "check_type", "query", "result_status", "created_at")
    list_filter = ("check_type", "result_status")
    search_fields = ("query", "user__username")
    autocomplete_fields = ("user", "product", "ingredient", "brand", "ocr_request")
    readonly_fields = ("created_at", "updated_at")


@admin.register(FavoriteItem)
class FavoriteItemAdmin(admin.ModelAdmin):
    list_display = ("user", "target_display", "created_at")
    search_fields = ("user__username", "product__name", "ingredient__name", "brand__name")
    autocomplete_fields = ("user", "product", "ingredient", "brand")
    readonly_fields = ("created_at", "updated_at")

    @admin.display(description="Объект")
    def target_display(self, obj):
        return obj.target
