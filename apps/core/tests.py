from django.test import TestCase
import requests


class HomeSearchTests(TestCase):
    def test_home_can_find_cococola_from_offline_catalog(self):
        response = self.client.get("/", {"q": "CocoCola"})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Coca-Cola")
        self.assertContains(response, "Zeekr offline catalog")

    def test_home_can_analyze_russian_ingredient_without_external_sources(self):
        response = self.client.get("/", {"q": "желатин"})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Локальный анализ без OpenAI и без базы")
        self.assertContains(response, "Gelatin is treated as haram unless halal origin is confirmed.")

    def test_home_can_find_brand_from_russian_query_variant(self):
        from unittest.mock import patch

        registry_html = """
        <html><body>
        <h1>Certified Halal Products</h1>
        <div>Nestle Central &amp; West Africa Ltd.</div>
        </body></html>
        """

        class MockResponse:
            def __init__(self, text):
                self.text = text

            def raise_for_status(self):
                return None

            def json(self):
                return {}

        with patch("apps.catalog.services.requests.get") as mock_get, patch(
            "apps.catalog.services.AIExplanationService.build_openai_name_analysis"
        ) as mock_ai:
            mock_get.return_value = MockResponse(registry_html)
            mock_ai.return_value = None

            response = self.client.get("/", {"q": "Нестле"})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Nestle Central &amp; West Africa Ltd.")

    def test_home_can_find_brand_from_ifanca_registry(self):
        from unittest.mock import patch

        registry_html = """
        <html><body>
        <h1>Certified Halal Products</h1>
        <div>Abbott</div>
        <div>Nestle Central &amp; West Africa Ltd.</div>
        <div>Other Company</div>
        </body></html>
        """

        class MockResponse:
            def __init__(self, text):
                self.text = text

            def raise_for_status(self):
                return None

            def json(self):
                return {}

        with patch("apps.catalog.services.requests.get") as mock_get, patch(
            "apps.catalog.services.AIExplanationService.build_openai_name_analysis"
        ) as mock_ai:
            mock_get.return_value = MockResponse(registry_html)
            mock_ai.return_value = None

            response = self.client.get("/", {"q": "Nestle"})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Nestle Central &amp; West Africa Ltd.")
        self.assertContains(response, "IFANCA")

    def test_home_can_fallback_to_ai_name_analysis(self):
        from apps.catalog.constants import DOUBTFUL

        with (
            self.settings(OPENAI_API_KEY="test-key"),
        ):
            from unittest.mock import patch

            with patch("apps.catalog.services.requests.get") as mock_get, patch(
                "apps.catalog.services.AIExplanationService.build_openai_name_analysis"
            ) as mock_ai:
                mock_get.side_effect = requests.RequestException("network unavailable")
                mock_ai.return_value = {
                    "product_name": "Coco Cola",
                    "brand_name": "Coca-Cola",
                    "category": "beverages",
                    "country": "Kyrgyzstan",
                    "likely_ingredients_text": "water, sugar, flavors",
                    "final_status": DOUBTFUL,
                    "final_reason": "Name-based AI analysis without exact manufacturer label.",
                    "confidence_score": "68.00",
                    "ai_summary": "Likely doubtful until the exact label is checked.",
                    "ingredients": [
                        {
                            "name": "water",
                            "normalized_name": "water",
                            "status": "halal",
                            "reason": "Water is halal.",
                            "confidence": "95.00",
                            "matched_by": "ai_name",
                        }
                    ],
                }

                response = self.client.get("/", {"q": "CocoCola"})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Coco Cola")
        self.assertContains(response, "OpenAI name analysis")

    def test_home_prefers_ai_name_analysis_when_api_key_is_configured(self):
        from apps.catalog.constants import DOUBTFUL

        with self.settings(OPENAI_API_KEY="test-key"):
            from unittest.mock import patch

            with patch("apps.catalog.services.AIExplanationService.build_openai_name_analysis") as mock_ai:
                mock_ai.return_value = {
                    "product_name": "Coco Cola AI",
                    "brand_name": "Coca-Cola",
                    "category": "beverages",
                    "country": "Kyrgyzstan",
                    "likely_ingredients_text": "water, sugar, flavors",
                    "final_status": DOUBTFUL,
                    "final_reason": "AI result should win over offline catalog when API is configured.",
                    "confidence_score": "69.00",
                    "ai_summary": "AI-first result.",
                    "ingredients": [],
                }

                response = self.client.get("/", {"q": "CocoCola"})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Coco Cola AI")
        self.assertContains(response, "OpenAI name analysis")
