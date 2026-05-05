from decimal import Decimal
from io import BytesIO
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image
from rest_framework.test import APIClient

from .constants import CHECK_TYPE_PRODUCT, HALAL, HARAM
from .models import Brand, ExternalProductCache, FavoriteItem, Ingredient, Product, ProductCheckRequest, SearchHistory
from .services import ExternalCatalogService, UserActivityService


def build_test_image(name="label.png"):
    image = Image.new("RGB", (32, 32), color="white")
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/png")


@override_settings(CELERY_TASK_ALWAYS_EAGER=True, CELERY_TASK_EAGER_PROPAGATES=True)
class OCRApiTests(TestCase):
    def setUp(self):
        self.temp_media = TemporaryDirectory()
        self.addCleanup(self.temp_media.cleanup)
        self.settings_override = override_settings(MEDIA_ROOT=self.temp_media.name)
        self.settings_override.enable()
        self.addCleanup(self.settings_override.disable)
        self.client = APIClient()
        self.user = get_user_model().objects.create_user(username="amira", password="secret123")
        self.client.force_authenticate(self.user)
        Ingredient.objects.create(
            name="Gelatin",
            status=HARAM,
            reason="Animal-derived gelatin is not halal by default.",
            confidence_score=Decimal("95.00"),
        )

    @patch("apps.catalog.services.OCRService.extract_text", return_value="Ingredients: gelatin, sugar")
    def test_ocr_request_runs_in_celery_and_saves_structured_analysis(self, _mock_extract):
        response = self.client.post(
            reverse("catalog:api-ocr-requests-list"),
            {"title": "Candy", "country": "KG", "image": build_test_image()},
            format="multipart",
        )

        self.assertEqual(response.status_code, 202)
        request_obj = ProductCheckRequest.objects.get()
        self.assertEqual(request_obj.processing_status, ProductCheckRequest.PROCESSING_COMPLETED)
        self.assertEqual(request_obj.final_status, HARAM)
        self.assertIn("verdict", request_obj.ai_analysis_json)
        self.assertEqual(request_obj.ai_analysis_json["verdict"]["status"], HARAM)
        self.assertEqual(request_obj.ingredient_results.count(), 2)
        self.assertContains(
            self.client.get(reverse("catalog:api-ocr-requests-status", args=[request_obj.pk])),
            ProductCheckRequest.PROCESSING_COMPLETED,
            status_code=200,
        )

    @patch("apps.catalog.services.AIExplanationService.build_openai_photo_analysis")
    @patch("apps.catalog.services.OCRService.extract_text", return_value="")
    def test_ocr_request_can_be_analyzed_by_ai_without_internal_db(self, _mock_extract, mock_ai_analysis):
        mock_ai_analysis.return_value = {
            "product_name": "Marshmallow",
            "extracted_text": "glucose syrup, sugar, gelatin",
            "final_status": HARAM,
            "final_reason": "Gelatin was detected from the product photo.",
            "confidence_score": "92.00",
            "ai_summary": "Product looks haram because gelatin is visible on the label.",
            "ingredients": [
                {
                    "name": "glucose syrup",
                    "normalized_name": "glucose syrup",
                    "status": HALAL,
                    "reason": "Usually plant-based.",
                    "confidence": "71.00",
                    "matched_by": "ai_vision",
                },
                {
                    "name": "gelatin",
                    "normalized_name": "gelatin",
                    "status": HARAM,
                    "reason": "Likely animal-derived unless certified halal.",
                    "confidence": "92.00",
                    "matched_by": "ai_vision",
                },
            ],
        }

        response = self.client.post(
            reverse("catalog:api-ocr-requests-list"),
            {"title": "Marshmallow", "country": "KG", "image": build_test_image("marshmallow.png")},
            format="multipart",
        )

        self.assertEqual(response.status_code, 202)
        request_obj = ProductCheckRequest.objects.get(title="Marshmallow")
        self.assertEqual(request_obj.processing_status, ProductCheckRequest.PROCESSING_COMPLETED)
        self.assertEqual(request_obj.final_status, HARAM)
        self.assertIn("openai_vision", request_obj.ai_analysis_json["sources"])
        self.assertIn("gelatin", request_obj.cleaned_ingredients_text)
        self.assertEqual(request_obj.ingredient_results.count(), 2)


class UserActivityServiceTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="user1", password="secret123")
        self.brand = Brand.objects.create(name="Acme")
        self.product = Product.objects.create(name="Vanilla Cola", brand=self.brand, halal_status=HALAL)
        self.service = UserActivityService()

    def test_history_deduplicates_recent_entries(self):
        first = self.service.record_history(
            user=self.user,
            check_type=CHECK_TYPE_PRODUCT,
            query=self.product.name,
            result_status=HALAL,
            product=self.product,
        )

        second = self.service.record_history(
            user=self.user,
            check_type=CHECK_TYPE_PRODUCT,
            query=self.product.name,
            result_status=HARAM,
            product=self.product,
        )

        self.assertEqual(first.pk, second.pk)
        self.assertEqual(SearchHistory.objects.count(), 1)
        first.refresh_from_db()
        self.assertEqual(first.result_status, HARAM)

    def test_history_keeps_only_latest_200_items(self):
        base_time = timezone.now() - timezone.timedelta(days=3)
        for index in range(205):
            entry = SearchHistory.objects.create(
                user=self.user,
                check_type=CHECK_TYPE_PRODUCT,
                query=f"query-{index}",
                result_status=HALAL,
                product=self.product,
            )
            SearchHistory.objects.filter(pk=entry.pk).update(created_at=base_time + timezone.timedelta(minutes=index))

        self.service.record_history(
            user=self.user,
            check_type=CHECK_TYPE_PRODUCT,
            query="latest-query",
            result_status=HALAL,
            product=self.product,
        )

        self.assertEqual(SearchHistory.objects.filter(user=self.user).count(), 200)
        self.assertFalse(SearchHistory.objects.filter(user=self.user, query="query-0").exists())


class FavoriteApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = get_user_model().objects.create_user(username="favuser", password="secret123")
        self.client.force_authenticate(self.user)
        self.brand = Brand.objects.create(name="Favorites Brand")
        self.product = Product.objects.create(name="Favorite Product", brand=self.brand, halal_status=HALAL)
        self.ocr_request = ProductCheckRequest.objects.create(title="OCR Favorite", image=build_test_image("favorite.png"))

    def test_toggle_favorite_adds_and_removes_item(self):
        url = reverse("catalog:api-favorites-toggle")

        created_response = self.client.post(url, {"content_type": "product", "slug": self.product.slug}, format="json")
        removed_response = self.client.post(url, {"content_type": "product", "slug": self.product.slug}, format="json")

        self.assertEqual(created_response.status_code, 201)
        self.assertEqual(removed_response.status_code, 200)
        self.assertEqual(FavoriteItem.objects.filter(user=self.user).count(), 0)

    def test_toggle_ocr_request_favorite_by_id(self):
        response = self.client.post(
            reverse("catalog:api-favorites-toggle"),
            {"content_type": "ocr_request", "object_id": self.ocr_request.pk},
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        favorite = FavoriteItem.objects.get(user=self.user)
        self.assertEqual(favorite.ocr_request_id, self.ocr_request.pk)


@override_settings(
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "catalog-tests"}}
)
class ExternalCatalogServiceTests(TestCase):
    def setUp(self):
        cache.clear()
        self.brand = Brand.objects.create(name="Cache Brand")
        self.product = Product.objects.create(
            name="Cache Product",
            brand=self.brand,
            halal_status=HALAL,
            full_ingredients_text="sugar, water",
            source_name="OpenFoodFacts",
        )
        self.service = ExternalCatalogService()

    @patch("apps.catalog.services.requests.get")
    def test_search_uses_fresh_cache_without_http_call(self, mock_get):
        ExternalProductCache.objects.create(
            external_id="off-1",
            query="cache product",
            provider="OpenFoodFacts",
            payload={"product_name": "Cache Product"},
            normalized_name=self.product.name,
            product=self.product,
        )

        result = self.service.search_and_cache_product("cache product")

        self.assertEqual(result.pk, self.product.pk)
        mock_get.assert_not_called()
        self.assertEqual(self.service.available_sources(), ["OpenFoodFacts"])

    @patch("apps.catalog.services.requests.get")
    def test_search_fetches_openfoodfacts_when_cache_missing(self, mock_get):
        mock_response = Mock()
        mock_response.json.return_value = {
            "products": [
                {
                    "id": "remote-1",
                    "product_name": "Remote Product",
                    "brands": "Remote Brand",
                    "ingredients_text": "water, sugar",
                    "code": "12345",
                    "countries": "Kyrgyzstan",
                    "url": "https://example.test/product",
                }
            ]
        }
        mock_response.raise_for_status.return_value = None
        mock_get.return_value = mock_response

        result = self.service.search_and_cache_product("remote product")

        self.assertEqual(result.name, "Remote Product")
        self.assertEqual(result.source_name, "OpenFoodFacts")
        self.assertTrue(ExternalProductCache.objects.filter(external_id="remote-1").exists())

        mock_get.reset_mock()
        cached_result = self.service.search_and_cache_product("remote product")

        self.assertEqual(cached_result.pk, result.pk)
        mock_get.assert_not_called()
