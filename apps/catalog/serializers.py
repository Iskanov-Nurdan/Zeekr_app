from rest_framework import serializers

from .models import Brand, FavoriteItem, Ingredient, OCRIngredientResult, Product, ProductCheckRequest, SearchHistory


class BrandSerializer(serializers.ModelSerializer):
    class Meta:
        model = Brand
        fields = [
            "id",
            "name",
            "slug",
            "country",
            "description",
            "website",
            "boycott_status",
            "boycott_reason",
            "categories",
            "source_name",
        ]


class IngredientSerializer(serializers.ModelSerializer):
    class Meta:
        model = Ingredient
        fields = [
            "id",
            "name",
            "slug",
            "aliases",
            "category",
            "status",
            "description",
            "origin",
            "reason",
            "possible_risks",
            "typical_usage",
            "confidence_score",
            "source_type",
            "source_name",
        ]


class ProductSerializer(serializers.ModelSerializer):
    brand = BrandSerializer(read_only=True)

    class Meta:
        model = Product
        fields = [
            "id",
            "name",
            "slug",
            "brand",
            "category",
            "barcode",
            "country",
            "description",
            "full_ingredients_text",
            "halal_status",
            "status_reason",
            "confidence_score",
            "updated_from_source_at",
            "source_name",
            "source_url",
        ]


class OCRIngredientResultSerializer(serializers.ModelSerializer):
    ingredient = IngredientSerializer(read_only=True)

    class Meta:
        model = OCRIngredientResult
        fields = [
            "id",
            "raw_name",
            "normalized_name",
            "status",
            "reason",
            "confidence_score",
            "ingredient",
        ]


class ProductCheckRequestSerializer(serializers.ModelSerializer):
    ingredient_results = OCRIngredientResultSerializer(many=True, read_only=True)

    class Meta:
        model = ProductCheckRequest
        fields = [
            "id",
            "title",
            "country",
            "image",
            "processing_status",
            "celery_task_id",
            "raw_ocr_text",
            "cleaned_ingredients_text",
            "final_status",
            "final_reason",
            "confidence_score",
            "ai_summary",
            "ai_analysis_json",
            "source_name",
            "created_at",
            "ingredient_results",
        ]


class OCRCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProductCheckRequest
        fields = ["title", "country", "image"]


class SearchHistorySerializer(serializers.ModelSerializer):
    product = ProductSerializer(read_only=True)
    ingredient = IngredientSerializer(read_only=True)
    brand = BrandSerializer(read_only=True)
    ocr_request = ProductCheckRequestSerializer(read_only=True)

    class Meta:
        model = SearchHistory
        fields = [
            "id",
            "check_type",
            "query",
            "result_status",
            "created_at",
            "product",
            "ingredient",
            "brand",
            "ocr_request",
        ]


class FavoriteItemSerializer(serializers.ModelSerializer):
    target_type = serializers.SerializerMethodField()
    target_name = serializers.SerializerMethodField()
    target_slug = serializers.SerializerMethodField()
    target_id = serializers.SerializerMethodField()

    class Meta:
        model = FavoriteItem
        fields = ["id", "created_at", "target_type", "target_name", "target_slug", "target_id"]

    def get_target_type(self, obj):
        if obj.product_id:
            return "product"
        if obj.ingredient_id:
            return "ingredient"
        if obj.brand_id:
            return "brand"
        return "ocr_request"

    def get_target_name(self, obj):
        if obj.ocr_request_id:
            return obj.ocr_request.title or f"OCR #{obj.ocr_request_id}"
        return getattr(obj.target, "name", "")

    def get_target_slug(self, obj):
        return getattr(obj.target, "slug", "")

    def get_target_id(self, obj):
        return getattr(obj.target, "pk", None)


class FavoriteToggleSerializer(serializers.Serializer):
    content_type = serializers.ChoiceField(choices=["product", "ingredient", "brand", "ocr_request"])
    slug = serializers.SlugField(required=False, allow_blank=True)
    object_id = serializers.IntegerField(required=False, min_value=1)

    def validate(self, attrs):
        content_type = attrs["content_type"]
        if content_type == "ocr_request":
            if not attrs.get("object_id"):
                raise serializers.ValidationError({"object_id": "This field is required for OCR favorites."})
            attrs["slug"] = ""
            return attrs
        if not attrs.get("slug"):
            raise serializers.ValidationError({"slug": "This field is required for product, ingredient, and brand favorites."})
        attrs["object_id"] = None
        return attrs
