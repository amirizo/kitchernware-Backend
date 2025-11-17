from rest_framework import viewsets, permissions, status, filters
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.parsers import MultiPartParser, FormParser
from django.db import models
import django_filters
from .models import Product, ProductImage
from .serializers import (
    ProductListSerializer,
    ProductDetailSerializer,
    ProductCreateUpdateSerializer,
    ProductImageSerializer
)
from .filters import ProductFilter
from apps.core.permissions import IsAdminUser


class ProductViewSet(viewsets.ModelViewSet):
    queryset = Product.objects.select_related('category', 'created_by').prefetch_related('images')
    permission_classes = [permissions.IsAuthenticated]
    filter_backends = [django_filters.rest_framework.DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_class = ProductFilter
    search_fields = ['name', 'description', 'sku', 'brand']
    ordering_fields = ['name', 'price', 'stock', 'created_at']
    ordering = ['-created_at']
    parser_classes = [MultiPartParser, FormParser]

    def get_serializer_class(self):
        if self.action == 'list':
            return ProductListSerializer
        elif self.action in ['create', 'update', 'partial_update']:
            return ProductCreateUpdateSerializer
        return ProductDetailSerializer

    def get_permissions(self):
        if self.action in ['create', 'update', 'partial_update', 'destroy', 'upload_images']:
            permission_classes = [permissions.IsAuthenticated, IsAdminUser]
        else:
            permission_classes = [permissions.IsAuthenticated]
        return [permission() for permission in permission_classes]

    @action(detail=False, methods=['get'])
    def low_stock(self, request):
        low_stock_products = self.get_queryset().filter(stock__lte=models.F('min_stock'))
        serializer = ProductListSerializer(low_stock_products, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=['get'])
    def analytics(self, request):
        permission_classes = [IsAdminUser]
        self.check_permissions(request)

        products = self.get_queryset()
        total_products = products.count()
        total_selling_value = sum(p.price * p.stock for p in products) if products else 0
        total_cost_value = sum(p.cost_price * p.stock for p in products) if products else 0
        total_profit_value = total_selling_value - total_cost_value

        analytics = {
            'total_products': total_products,
            'total_selling_value': total_selling_value,
            'total_cost_value': total_cost_value,
            'total_profit_value': total_profit_value,
            'low_stock_count': products.filter(stock__lte=models.F('min_stock')).count(),
            'out_of_stock_count': products.filter(stock=0).count(),
        }
        return Response(analytics)

    @action(detail=True, methods=['post'])
    def upload_images(self, request, pk=None):
        product = self.get_object()
        images = request.FILES.getlist('images')

        if not images:
            return Response({'error': 'No images provided'}, status=status.HTTP_400_BAD_REQUEST)

        uploaded_images = []
        for idx, image in enumerate(images):
            product_image = ProductImage.objects.create(
                product=product,
                image=image,
                is_primary=idx == 0
            )
            uploaded_images.append(product_image)

        serializer = ProductImageSerializer(uploaded_images, many=True)
        return Response(serializer.data, status=status.HTTP_201_CREATED)
