from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Count, DecimalField, IntegerField, Max, OuterRef, Q, Subquery, Sum, Value
from django.db.models.functions import Coalesce
from rest_framework import filters, mixins, permissions, status, viewsets
from rest_framework.decorators import action, api_view, permission_classes
from rest_framework.response import Response

from apps.core.permissions import IsPlatformAdmin
from apps.core.tenancy import current_vendor
from apps.products.models import Product
from apps.sales.models import Sale
from apps.users.serializers import UserDetailSerializer

from .models import Vendor
from .serializers import ShopProfileSerializer, VendorCreateSerializer, VendorSerializer

User = get_user_model()
MONEY = DecimalField(max_digits=16, decimal_places=2)


def _count(model, **filters):
    """Per-vendor count as a subquery, so several counts don't multiply each other's joins."""
    qs = model.objects.filter(vendor=OuterRef('pk'), **filters).order_by().values('vendor')
    return Coalesce(Subquery(qs.annotate(n=Count('pk')).values('n')[:1], output_field=IntegerField()), Value(0))


def with_stats(qs):
    completed = Sale.objects.filter(vendor=OuterRef('pk'), status='completed').order_by().values('vendor')
    return qs.annotate(
        members_count=_count(User),
        products_count=_count(Product),
        sales_count=_count(Sale, status='completed'),
        revenue=Coalesce(
            Subquery(completed.annotate(t=Sum('total')).values('t')[:1], output_field=MONEY), Value(0), output_field=MONEY
        ),
        last_sale_at=Subquery(completed.annotate(m=Max('created_at')).values('m')[:1]),
    )


class VendorViewSet(
    mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin,
    mixins.UpdateModelMixin, viewsets.GenericViewSet,
):
    """
    Platform admins only: list, create, edit and suspend shops.
    Shops are never deleted through the API; suspend one instead (its data is kept).
    """
    permission_classes = [permissions.IsAuthenticated, IsPlatformAdmin]
    filter_backends = [filters.SearchFilter, filters.OrderingFilter]
    search_fields = ['name', 'slug', 'email', 'phone']
    ordering_fields = ['name', 'created_at', 'revenue', 'sales_count']
    ordering = ['name']

    def get_queryset(self):
        qs = with_stats(Vendor.objects.all())
        active = self.request.query_params.get('is_active')
        if active in ('true', 'false'):
            qs = qs.filter(is_active=active == 'true')
        return qs

    def get_serializer_class(self):
        return VendorCreateSerializer if self.action == 'create' else VendorSerializer

    def update(self, request, *args, **kwargs):
        # PUT and PATCH both change only the fields sent
        kwargs['partial'] = True
        return super().update(request, *args, **kwargs)

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        vendor = serializer.save()
        data = VendorSerializer(self.get_queryset().get(pk=vendor.pk), context={'request': request}).data
        return Response(data, status=status.HTTP_201_CREATED)

    @action(detail=False, methods=['get'])
    def summary(self, request):
        """Platform-wide totals for the overview tiles."""
        vendors = Vendor.objects.aggregate(total=Count('id'), active=Count('id', filter=Q(is_active=True)))
        sales = Sale.objects.filter(status='completed').aggregate(
            count=Count('id'), revenue=Coalesce(Sum('total'), Value(0), output_field=MONEY)
        )
        return Response({
            'vendors': vendors['total'],
            'active_vendors': vendors['active'],
            'suspended_vendors': vendors['total'] - vendors['active'],
            'members': User.objects.filter(vendor__isnull=False).count(),
            'sales_count': sales['count'],
            'revenue': float(sales['revenue']),
        })

    @action(detail=True, methods=['get'])
    def members(self, request, pk=None):
        vendor = self.get_object()
        users = vendor.members.order_by('role', 'first_name', 'email')
        return Response(UserDetailSerializer(users, many=True, context={'request': request}).data)

    @action(detail=True, methods=['post'])
    def reset_password(self, request, pk=None):
        """Set a new password for one of this shop's members (e.g. an owner who is locked out)."""
        vendor = self.get_object()
        member = vendor.members.filter(pk=request.data.get('user_id')).first()
        if member is None:
            return Response({'user_id': ['This person is not a member of the shop.']}, status=status.HTTP_400_BAD_REQUEST)
        password = str(request.data.get('password') or '')
        try:
            validate_password(password, member)
        except DjangoValidationError as exc:
            return Response({'password': list(exc.messages)}, status=status.HTTP_400_BAD_REQUEST)
        member.set_password(password)
        member.save(update_fields=['password'])
        return Response({'detail': f'Password changed for {member.get_full_name() or member.email}.'})


@api_view(['GET', 'PUT', 'PATCH'])
@permission_classes([permissions.IsAuthenticated])
def current_shop(request):
    """The signed-in user's shop. Everyone in the shop can read it; its administrators can edit it."""
    vendor = current_vendor(request)
    if request.method in ('PUT', 'PATCH'):
        if request.user.role != 'admin':
            return Response({'detail': 'Only shop administrators can change shop details.'}, status=status.HTTP_403_FORBIDDEN)
        serializer = ShopProfileSerializer(vendor, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)
    return Response(ShopProfileSerializer(vendor).data)
