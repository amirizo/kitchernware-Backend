from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Count, DecimalField, IntegerField, Max, OuterRef, Q, Subquery, Sum, Value
from datetime import timedelta

from django.db import transaction
from django.db.models import F
from django.db.models.functions import Coalesce, TruncDate
from django.utils import timezone
from rest_framework import filters, mixins, permissions, status, viewsets
from rest_framework.decorators import action, api_view, permission_classes
from rest_framework.response import Response

from apps.core.permissions import IsPlatformAdmin
from apps.core.tenancy import current_vendor
from apps.products.models import Product
from apps.sales.models import Sale
from apps.users.serializers import UserDetailSerializer

from .models import Vendor
from .serializers import ShopProfileSerializer, VendorCreateSerializer, VendorSerializer, unique_username

User = get_user_model()
MONEY = DecimalField(max_digits=16, decimal_places=2)


def _count(model, **filters):
    """Per-vendor count as a subquery, so several counts don't multiply each other's joins."""
    qs = model.objects.filter(vendor=OuterRef('pk'), **filters).order_by().values('vendor')
    return Coalesce(Subquery(qs.annotate(n=Count('pk')).values('n')[:1], output_field=IntegerField()), Value(0))


def daily_trend(sales, days=30):
    """Revenue and sales count per day for the last `days` days, with empty days filled in."""
    today = timezone.localdate()
    start = today - timedelta(days=days - 1)
    rows = (
        sales.filter(created_at__date__gte=start)
        .annotate(day=TruncDate('created_at'))
        .values('day')
        .annotate(revenue=Sum('total'), count=Count('id'))
    )
    by_day = {r['day']: r for r in rows}
    out = []
    for i in range(days):
        d = start + timedelta(days=i)
        r = by_day.get(d)
        out.append({'date': d.isoformat(), 'revenue': float(r['revenue']) if r else 0.0, 'sales': r['count'] if r else 0})
    return out


def period_totals(sales, start, end=None):
    qs = sales.filter(created_at__gte=start)
    if end is not None:
        qs = qs.filter(created_at__lt=end)
    agg = qs.aggregate(count=Count('id'), revenue=Coalesce(Sum('total'), Value(0), output_field=MONEY))
    return float(agg['revenue']), agg['count']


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
        completed = Sale.objects.filter(status='completed')
        now = timezone.now()
        month_ago = now - timedelta(days=30)
        revenue_30d, sales_30d = period_totals(completed, month_ago)
        revenue_prev_30d, _ = period_totals(completed, now - timedelta(days=60), month_ago)

        top = (
            Vendor.objects.annotate(
                revenue_30d=Coalesce(
                    Sum('sales__total', filter=Q(sales__status='completed', sales__created_at__gte=month_ago)),
                    Value(0), output_field=MONEY,
                ),
                sales_30d=Count('sales', filter=Q(sales__status='completed', sales__created_at__gte=month_ago)),
            )
            .filter(sales_30d__gt=0)
            .order_by('-revenue_30d')[:5]
        )
        quiet = with_stats(Vendor.objects.filter(is_active=True)).filter(
            Q(last_sale_at__lt=now - timedelta(days=14)) | Q(last_sale_at__isnull=True)
        ).count()

        return Response({
            'vendors': vendors['total'],
            'active_vendors': vendors['active'],
            'suspended_vendors': vendors['total'] - vendors['active'],
            'new_vendors_30d': Vendor.objects.filter(created_at__gte=month_ago).count(),
            'quiet_vendors': quiet,
            'members': User.objects.filter(vendor__isnull=False).count(),
            'sales_count': sales['count'],
            'revenue': float(sales['revenue']),
            'revenue_30d': revenue_30d,
            'revenue_prev_30d': revenue_prev_30d,
            'sales_30d': sales_30d,
            'trend': daily_trend(completed),
            'top_vendors': [
                {'id': v.id, 'name': v.name, 'revenue': float(v.revenue_30d), 'sales': v.sales_30d, 'is_active': v.is_active}
                for v in top
            ],
        })

    @action(detail=True, methods=['get'])
    def activity(self, request, pk=None):
        """One shop's last 30 days: sales trend, stock warnings and the latest sales."""
        vendor = self.get_object()
        completed = Sale.objects.filter(vendor=vendor, status='completed')
        now = timezone.now()
        month_ago = now - timedelta(days=30)
        revenue_30d, sales_30d = period_totals(completed, month_ago)
        revenue_prev_30d, _ = period_totals(completed, now - timedelta(days=60), month_ago)
        products = Product.objects.filter(vendor=vendor, is_active=True)
        recent = completed.select_related('seller').order_by('-created_at')[:8]
        return Response({
            'revenue_30d': revenue_30d,
            'revenue_prev_30d': revenue_prev_30d,
            'sales_30d': sales_30d,
            'low_stock': products.filter(stock__gt=0, stock__lte=F('min_stock')).count(),
            'out_of_stock': products.filter(stock__lte=0).count(),
            'trend': daily_trend(completed),
            'recent_sales': [
                {
                    'id': s.id,
                    'receipt_number': s.receipt_number,
                    'total': float(s.total),
                    'payment_method': s.payment_method,
                    'seller': s.seller.get_full_name() or s.seller.email,
                    'created_at': s.created_at,
                }
                for s in recent
            ],
        })

    @action(detail=True, methods=['get', 'post'])
    def members(self, request, pk=None):
        """GET: the shop's team. POST: add someone to it (first_name, last_name, email, phone, role, password)."""
        vendor = self.get_object()
        if request.method == 'POST':
            return self._add_member(request, vendor)
        users = vendor.members.order_by('role', 'first_name', 'email')
        return Response(UserDetailSerializer(users, many=True, context={'request': request}).data)

    def _add_member(self, request, vendor):
        data = request.data
        email = str(data.get('email') or '').strip().lower()
        first_name = str(data.get('first_name') or '').strip()
        role = data.get('role') or 'seller'
        password = str(data.get('password') or '')
        errors = {}
        if not first_name:
            errors['first_name'] = ['Enter a first name.']
        if not email or '@' not in email:
            errors['email'] = ['Enter a valid email address.']
        elif User.objects.filter(email__iexact=email).exists():
            errors['email'] = ['An account with this email already exists.']
        if role not in ('admin', 'seller'):
            errors['role'] = ['Choose Admin or Seller.']
        try:
            validate_password(password)
        except DjangoValidationError as exc:
            errors['password'] = list(exc.messages)
        if errors:
            return Response(errors, status=status.HTTP_400_BAD_REQUEST)
        user = User(
            vendor=vendor, role=role, email=email, username=unique_username(email),
            first_name=first_name, last_name=str(data.get('last_name') or '').strip(),
            phone=str(data.get('phone') or '').strip(),
        )
        user.set_password(password)
        user.save()
        return Response(UserDetailSerializer(user, context={'request': request}).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['put', 'patch'], url_path=r'members/(?P<user_id>\d+)')
    def member_detail(self, request, pk=None, user_id=None):
        """Change a member's role or switch their account off/on. A shop always keeps one active admin."""
        vendor = self.get_object()
        member = vendor.members.filter(pk=user_id).first()
        if member is None:
            return Response({'detail': 'This person is not a member of the shop.'}, status=status.HTTP_404_NOT_FOUND)
        role = request.data.get('role', member.role)
        is_active = request.data.get('is_active', member.is_active)
        if isinstance(is_active, str):
            is_active = is_active.lower() == 'true'
        if role not in ('admin', 'seller'):
            return Response({'role': ['Choose Admin or Seller.']}, status=status.HTTP_400_BAD_REQUEST)
        loses_admin = member.role == 'admin' and member.is_active and (role != 'admin' or not is_active)
        with transaction.atomic():
            if loses_admin and not vendor.members.filter(role='admin', is_active=True).exclude(pk=member.pk).exists():
                return Response(
                    {'detail': 'A shop needs at least one active admin. Make someone else an admin first.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            member.role = role
            member.is_active = bool(is_active)
            member.save(update_fields=['role', 'is_active'])
        return Response(UserDetailSerializer(member, context={'request': request}).data)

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
        serializer = ShopProfileSerializer(vendor, data=request.data, partial=True, context={'request': request})
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)
    return Response(ShopProfileSerializer(vendor, context={'request': request}).data)
