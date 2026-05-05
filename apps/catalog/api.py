from django.shortcuts import get_object_or_404
from rest_framework import mixins, permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response

from .models import Brand, FavoriteItem, Ingredient, Product, ProductCheckRequest, SearchHistory
from .serializers import (
    BrandSerializer,
    FavoriteItemSerializer,
    FavoriteToggleSerializer,
    IngredientSerializer,
    OCRCreateSerializer,
    ProductCheckRequestSerializer,
    ProductSerializer,
    SearchHistorySerializer,
)
from .services import ExternalCatalogService, UserActivityService
from .tasks import analyze_ocr_request_task


class ProductViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = ProductSerializer
    lookup_field = "slug"

    def get_queryset(self):
        queryset = Product.objects.select_related("brand").all()
        query = self.request.query_params.get("query")
        status_value = self.request.query_params.get("status")
        country = self.request.query_params.get("country")
        brand = self.request.query_params.get("brand")
        if query:
            queryset = queryset.search(query)
        if status_value:
            queryset = queryset.filter(halal_status=status_value)
        if country:
            queryset = queryset.filter(country__icontains=country)
        if brand:
            queryset = queryset.filter(brand__name__icontains=brand)
        if query and not queryset.exists():
            imported_product = ExternalCatalogService().search_and_cache_product(query)
            if imported_product:
                queryset = Product.objects.filter(pk=imported_product.pk).select_related("brand")
        return queryset


class IngredientViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = IngredientSerializer
    queryset = Ingredient.objects.all()
    lookup_field = "slug"

    def get_queryset(self):
        queryset = super().get_queryset()
        query = self.request.query_params.get("query")
        status_value = self.request.query_params.get("status")
        if query:
            queryset = queryset.search(query)
        if status_value:
            queryset = queryset.filter(status=status_value)
        return queryset


class BrandViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = BrandSerializer
    queryset = Brand.objects.all()
    lookup_field = "slug"

    def get_queryset(self):
        queryset = super().get_queryset()
        query = self.request.query_params.get("query")
        boycott_status = self.request.query_params.get("boycott_status")
        if query:
            queryset = queryset.search(query)
        if boycott_status:
            queryset = queryset.filter(boycott_status=boycott_status)
        return queryset


class OCRRequestViewSet(mixins.CreateModelMixin, mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    parser_classes = [MultiPartParser, FormParser]
    queryset = ProductCheckRequest.objects.prefetch_related("ingredient_results__ingredient").all()

    def get_permissions(self):
        if self.action == "list":
            return [permissions.IsAuthenticated()]
        return [permissions.AllowAny()]

    def get_serializer_class(self):
        if self.action == "create":
            return OCRCreateSerializer
        return ProductCheckRequestSerializer

    def get_queryset(self):
        queryset = super().get_queryset()
        if self.action == "list" and self.request.user.is_authenticated:
            return queryset.filter(created_by=self.request.user)
        return queryset

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        ocr_request = serializer.save(
            created_by=request.user if request.user.is_authenticated else None,
            processing_status=ProductCheckRequest.PROCESSING_PENDING,
        )
        async_result = analyze_ocr_request_task.delay(ocr_request.pk)
        ocr_request.celery_task_id = async_result.id or ""
        ocr_request.save(update_fields=["celery_task_id", "updated_at"])
        response_serializer = ProductCheckRequestSerializer(ocr_request, context={"request": request})
        return Response(response_serializer.data, status=status.HTTP_202_ACCEPTED)

    @action(detail=True, methods=["get"])
    def status(self, request, pk=None):
        ocr_request = self.get_object()
        serializer = ProductCheckRequestSerializer(ocr_request, context={"request": request})
        return Response(serializer.data)


class SearchHistoryViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    permission_classes = [permissions.IsAuthenticated]
    serializer_class = SearchHistorySerializer

    def get_queryset(self):
        return SearchHistory.objects.filter(user=self.request.user).select_related(
            "product", "brand", "ingredient", "ocr_request"
        )


class FavoriteViewSet(mixins.ListModelMixin, mixins.DestroyModelMixin, viewsets.GenericViewSet):
    permission_classes = [permissions.IsAuthenticated]
    serializer_class = FavoriteItemSerializer
    queryset = FavoriteItem.objects.select_related("product", "ingredient", "brand", "ocr_request").all()
    activity_service = UserActivityService()

    def get_queryset(self):
        return super().get_queryset().filter(user=self.request.user)

    @action(detail=False, methods=["post"])
    def toggle(self, request):
        serializer = FavoriteToggleSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        model_map = {
            "product": Product,
            "ingredient": Ingredient,
            "brand": Brand,
            "ocr_request": ProductCheckRequest,
        }
        content_type = serializer.validated_data["content_type"]
        if content_type == "ocr_request":
            target = get_object_or_404(model_map[content_type], pk=serializer.validated_data["object_id"])
        else:
            target = get_object_or_404(model_map[content_type], slug=serializer.validated_data["slug"])
        created, favorite = self.activity_service.toggle_favorite(
            user=request.user,
            content_type=content_type,
            target=target,
        )
        if created:
            return Response(
                {"created": True, "favorite": FavoriteItemSerializer(favorite).data},
                status=status.HTTP_201_CREATED,
            )
        return Response({"created": False}, status=status.HTTP_200_OK)
