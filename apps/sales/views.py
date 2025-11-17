from rest_framework import viewsets, permissions, status, filters
from rest_framework.decorators import action
from rest_framework.response import Response
from django.db.models import Sum, Count
from .models import Sale, SaleItem
from .serializers import SaleListSerializer, SaleDetailSerializer, SaleCreateSerializer
from apps.core.permissions import IsAdminUser, IsSellerOrAdmin


class SaleViewSet(viewsets.ModelViewSet):
    queryset = Sale.objects.select_related('seller').prefetch_related('items')
    permission_classes = [permissions.IsAuthenticated]
    filter_backends = [filters.SearchFilter, filters.OrderingFilter]
    search_fields = ['receipt_number', 'customer_name']
    ordering_fields = ['created_at', 'total']
    ordering = ['-created_at']

    def get_serializer_class(self):
        if self.action == 'list':
            return SaleListSerializer
        elif self.action == 'create':
            return SaleCreateSerializer
        return SaleDetailSerializer

    def get_queryset(self):
        user = self.request.user
        if user.role == 'admin':
            return super().get_queryset()
        return super().get_queryset().filter(seller=user)

    def get_permissions(self):
        if self.action in ['destroy']:
            permission_classes = [permissions.IsAuthenticated, IsAdminUser]
        else:
            permission_classes = [permissions.IsAuthenticated]
        return [permission() for permission in permission_classes]

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        if serializer.is_valid():
            sale = serializer.save()
            return Response(SaleDetailSerializer(sale).data, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    @action(detail=False, methods=['get'])
    def my_sales(self, request):
        sales = self.get_queryset().filter(seller=request.user)
        serializer = SaleListSerializer(sales, many=True)
        return Response(serializer.data)

    @action(detail=True, methods=['post'])
    def complete(self, request, pk=None):
        sale = self.get_object()
        if sale.status != 'pending':
            return Response({'error': 'Sale is not pending'}, status=status.HTTP_400_BAD_REQUEST)

        sale.status = 'completed'
        sale.save()
        return Response(SaleDetailSerializer(sale).data)
