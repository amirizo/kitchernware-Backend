from rest_framework import viewsets, permissions, filters
from .models import InventoryTransaction
from .serializers import InventoryTransactionSerializer
from apps.core.permissions import IsAdminUser


class InventoryTransactionViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = InventoryTransaction.objects.select_related('product', 'created_by')
    serializer_class = InventoryTransactionSerializer
    permission_classes = [permissions.IsAuthenticated, IsAdminUser]
    filter_backends = [filters.SearchFilter, filters.OrderingFilter]
    search_fields = ['product__name', 'reference_number']
    ordering_fields = ['created_at']
    ordering = ['-created_at']
