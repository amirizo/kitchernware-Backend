from django.db.models import Q
import django_filters
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import viewsets, permissions, filters
from .models import InventoryTransaction
from .serializers import InventoryTransactionSerializer
from apps.core.permissions import IsAdminUser
from apps.core.tenancy import VendorScopedMixin


class MovementFilter(django_filters.FilterSet):
    # in: deliveries, returns, upward corrections · out: sales, downward corrections · adjust: corrections only
    direction = django_filters.ChoiceFilter(
        method='filter_direction', choices=[('in', 'In'), ('out', 'Out'), ('adjust', 'Corrections')]
    )

    class Meta:
        model = InventoryTransaction
        fields = ['product', 'transaction_type']

    def filter_direction(self, queryset, name, value):
        if value == 'in':
            return queryset.filter(Q(transaction_type__in=['purchase', 'return']) | Q(transaction_type='adjustment', quantity__gt=0))
        if value == 'out':
            return queryset.filter(Q(transaction_type='sale') | Q(transaction_type='adjustment', quantity__lt=0))
        if value == 'adjust':
            return queryset.filter(transaction_type='adjustment')
        return queryset


class InventoryTransactionViewSet(VendorScopedMixin, viewsets.ReadOnlyModelViewSet):
    vendor_lookup = 'product__vendor'
    queryset = InventoryTransaction.objects.select_related('product', 'created_by')
    serializer_class = InventoryTransactionSerializer
    permission_classes = [permissions.IsAuthenticated, IsAdminUser]
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_class = MovementFilter
    search_fields = ['product__name', 'reference_number']
    ordering_fields = ['created_at']
    ordering = ['-created_at']
