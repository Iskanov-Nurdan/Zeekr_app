from django.conf import settings
from django.contrib import messages
from django.shortcuts import redirect, render

from apps.catalog.forms import OCRUploadForm, ProductSearchForm
from apps.catalog.models import Brand, Ingredient, Product
from apps.catalog.services import (
    CuratedCatalogService,
    ExternalCatalogService,
    OfficialHalalSourcesService,
    ProductAnalyzerService,
    build_query_variants,
)
from apps.catalog.tasks import analyze_ocr_request_task


analyzer_service = ProductAnalyzerService()
curated_catalog_service = CuratedCatalogService()
external_catalog_service = ExternalCatalogService()
official_sources_service = OfficialHalalSourcesService()


def home(request):
    query = request.GET.get("q", "").strip()
    ocr_form = OCRUploadForm()
    products = Product.objects.none()
    ingredients = Ingredient.objects.none()
    brands = Brand.objects.none()
    name_analysis_error = ""
    direct_ingredient_analysis = None

    if request.method == "POST":
        ocr_form = OCRUploadForm(request.POST, request.FILES)
        if ocr_form.is_valid():
            ocr_request = ocr_form.save(commit=False)
            if request.user.is_authenticated:
                ocr_request.created_by = request.user
            ocr_request.processing_status = ocr_request.PROCESSING_PENDING
            ocr_request.save()
            async_result = analyze_ocr_request_task.delay(ocr_request.pk)
            ocr_request.celery_task_id = async_result.id or ""
            ocr_request.save(update_fields=["celery_task_id", "updated_at"])
            messages.success(request, "Проверка по фото поставлена в очередь.")
            return redirect(ocr_request.get_absolute_url())

    if query:
        query_variants = build_query_variants(query)
        prefer_ai_name_analysis = bool(getattr(settings, "OPENAI_API_KEY", "").strip())
        for variant in query_variants:
            fast_ingredient_analysis = analyzer_service.ingredient_analyzer.analyze_name(variant)
            if fast_ingredient_analysis.status != "unknown":
                direct_ingredient_analysis = fast_ingredient_analysis
                break
        products = _collect_variant_results(Product, query_variants)
        ingredients = _collect_variant_results(Ingredient, query_variants)
        brands = _collect_variant_results(Brand, query_variants)
        if prefer_ai_name_analysis and not products and not brands:
            ai_product, _decisions, ai_error = analyzer_service.analyze_product_name_with_ai(" / ".join(query_variants))
            if ai_product:
                products = Product.objects.filter(pk=ai_product.pk).prefetch_related("product_ingredients__ingredient")[:5]
                name_analysis_error = ""
            elif ai_error:
                name_analysis_error = ai_error
        if not products and not brands:
            curated_match = curated_catalog_service.search(query_variants)
            if curated_match:
                curated_product, curated_brand = curated_catalog_service.sync_match(curated_match)
                if curated_product:
                    products = Product.objects.filter(pk=curated_product.pk).prefetch_related("product_ingredients__ingredient")[:5]
                if curated_brand:
                    brands = Brand.objects.filter(pk=curated_brand.pk)[:5]
                name_analysis_error = ""
        if direct_ingredient_analysis and not products and not ingredients and not brands:
            name_analysis_error = ""
        elif not products and not brands:
            official_match = None
            for variant in query_variants:
                official_match = official_sources_service.search(variant)
                if official_match:
                    break
            if official_match:
                official_product, official_brand = official_sources_service.sync_match(official_match)
                if official_product:
                    products = Product.objects.filter(pk=official_product.pk).prefetch_related("product_ingredients__ingredient")[:5]
                if official_brand:
                    brands = Brand.objects.filter(pk=official_brand.pk)[:5]
            elif official_sources_service.last_error:
                name_analysis_error = official_sources_service.last_error
        if not products and not brands:
            imported_product = None
            for variant in query_variants:
                imported_product = external_catalog_service.search_and_cache_product(variant)
                if imported_product:
                    break
            if imported_product:
                products = Product.objects.filter(pk=imported_product.pk).prefetch_related("product_ingredients__ingredient")[:5]
            else:
                name_analysis_error = external_catalog_service.last_error
        if not prefer_ai_name_analysis and not products and not brands:
            ai_product, _decisions, ai_error = analyzer_service.analyze_product_name_with_ai(" / ".join(query_variants))
            if ai_product:
                products = Product.objects.filter(pk=ai_product.pk).prefetch_related("product_ingredients__ingredient")[:5]
                name_analysis_error = ""
            elif ai_error:
                if name_analysis_error:
                    name_analysis_error = f"{name_analysis_error} {ai_error}"
                else:
                    name_analysis_error = ai_error
        if not direct_ingredient_analysis and not products and not ingredients and not brands:
            for variant in query_variants:
                direct_ingredient_analysis = analyzer_service.ingredient_analyzer.analyze_name(variant)
                if direct_ingredient_analysis.status != "unknown":
                    break
            if direct_ingredient_analysis and direct_ingredient_analysis.status == "unknown":
                direct_ingredient_analysis = None

    context = {
        "query": query,
        "product_count": Product.objects.count(),
        "ingredient_count": Ingredient.objects.count(),
        "brand_count": Brand.objects.count(),
        "products": products,
        "ingredients": ingredients,
        "brands": brands,
        "direct_ingredient_analysis": direct_ingredient_analysis,
        "name_analysis_error": name_analysis_error,
        "search_form": ProductSearchForm(initial={"query": query}),
        "ocr_form": ocr_form,
    }
    return render(request, "core/home.html", context)


def _collect_variant_results(model, query_variants, limit=5):
    ids = []
    for variant in query_variants:
        for item_id in model.objects.search(variant).values_list("id", flat=True)[:limit]:
            if item_id not in ids:
                ids.append(item_id)
            if len(ids) >= limit:
                break
        if len(ids) >= limit:
            break
    if not ids:
        return model.objects.none()
    return model.objects.filter(id__in=ids)[:limit]
