from rest_framework import permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.core.permissions import IsAdminUser
from apps.core.tenancy import VendorScopedMixin, current_vendor

from .models import Offer
from .serializers import OfferSerializer


class OfferViewSet(VendorScopedMixin, viewsets.ModelViewSet):
    """Administrators manage offers; the till reads them from each product's `offer`."""
    queryset = Offer.objects.select_related('product').prefetch_related('product__images')
    serializer_class = OfferSerializer
    permission_classes = [permissions.IsAuthenticated, IsAdminUser]

    def filter_queryset(self, queryset):
        queryset = super().filter_queryset(queryset)
        # An archived product isn't sold, so its offer is out of sight until the product is restored
        return queryset.filter(product__is_active=True) if self.action == 'list' else queryset

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        offers = serializer.save(vendor=current_vendor(request))
        return Response(self.get_serializer(offers, many=True).data, status=status.HTTP_201_CREATED)

    @action(detail=False, methods=['post'])
    def bulk_delete(self, request):
        """{ids: [...]}: remove several offers at once. Ids outside the shop are ignored."""
        ids = request.data.get('ids')
        if not isinstance(ids, list) or not ids or not all(type(i) is int for i in ids):
            return Response({'error': 'Pick at least one offer.'}, status=status.HTTP_400_BAD_REQUEST)
        deleted, _ = self.get_queryset().filter(pk__in=ids).delete()
        return Response({'deleted': deleted})
