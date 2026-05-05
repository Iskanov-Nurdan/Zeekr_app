from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .api import BrandViewSet, FavoriteViewSet, IngredientViewSet, OCRRequestViewSet, ProductViewSet, SearchHistoryViewSet

from .views import (
    BrandDetailView,
    BrandListView,
    BoycottListView,
    IngredientDetailView,
    IngredientListView,
    OCRDetailView,
    ProductDetailView,
    ProductListView,
    analyze_product_view,
    favorite_toggle_ocr_view,
    favorite_toggle_view,
    ocr_upload_view,
)

app_name = "catalog"

router = DefaultRouter()
router.register("products", ProductViewSet, basename="api-products")
router.register("ingredients", IngredientViewSet, basename="api-ingredients")
router.register("brands", BrandViewSet, basename="api-brands")
router.register("ocr-requests", OCRRequestViewSet, basename="api-ocr-requests")
router.register("history", SearchHistoryViewSet, basename="api-history")
router.register("favorites", FavoriteViewSet, basename="api-favorites")

urlpatterns = [
    path("api/", include(router.urls)),
    path("products/", ProductListView.as_view(), name="product_list"),
    path("products/<slug:slug>/", ProductDetailView.as_view(), name="product_detail"),
    path("products/<slug:slug>/analyze/", analyze_product_view, name="product_analyze"),
    path("ingredients/", IngredientListView.as_view(), name="ingredient_list"),
    path("ingredients/<slug:slug>/", IngredientDetailView.as_view(), name="ingredient_detail"),
    path("brands/", BrandListView.as_view(), name="brand_list"),
    path("brands/<slug:slug>/", BrandDetailView.as_view(), name="brand_detail"),
    path("boycott/", BoycottListView.as_view(), name="boycott_list"),
    path("ocr/", ocr_upload_view, name="ocr_upload"),
    path("ocr/<int:pk>/", OCRDetailView.as_view(), name="ocr_detail"),
    path("favorites/ocr/<int:pk>/toggle/", favorite_toggle_ocr_view, name="favorite_toggle_ocr"),
    path("favorites/<str:content_type>/<slug:slug>/toggle/", favorite_toggle_view, name="favorite_toggle"),
]
