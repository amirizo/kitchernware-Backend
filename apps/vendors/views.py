from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import validate_email
from django.db.models import Count, DecimalField, IntegerField, Max, OuterRef, Q, Subquery, Sum, Value
from datetime import timedelta

from django.db import transaction
from django.db.models import F
from django.db.models.functions import Coalesce, TruncDate
from django.utils import timezone
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import filters, generics, mixins, permissions, serializers, status, viewsets
from rest_framework.decorators import action, api_view, permission_classes
from rest_framework.response import Response

from apps.core.permissions import IsPlatformAdmin
from apps.core.tenancy import current_vendor
from apps.products.models import Product
from apps.sales.models import Sale
from apps.users.insights import member_insights
from apps.users.serializers import UserDetailSerializer

from apps.users.security import notify, set_new_password
from .models import Vendor
from .subscription import DUE_SOON_DAYS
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


def due_for_renewal(qs):
    """Active shops whose time has ended or ends within a week."""
    soon = timezone.localdate() + timedelta(days=DUE_SOON_DAYS)
    return qs.filter(is_active=True, subscription_ends_on__lte=soon).exclude(subscription=Vendor.FREE)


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
        if self.request.query_params.get('due') == 'true':
            qs = due_for_renewal(qs)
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
            'due_vendors': due_for_renewal(Vendor.objects.all()).count(),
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
        """
        Change a member's name, email, phone or role, or switch their account off/on: only the
        fields sent. A shop always keeps one active admin.
        """
        vendor = self.get_object()
        member = vendor.members.filter(pk=user_id).first()
        if member is None:
            return Response({'detail': 'This person is not a member of the shop.'}, status=status.HTTP_404_NOT_FOUND)
        role = request.data.get('role', member.role)
        is_active = request.data.get('is_active', member.is_active)
        if isinstance(is_active, str):
            is_active = is_active.lower() == 'true'
        if 'role' in request.data and role not in ('admin', 'seller'):
            return Response({'role': ['Choose Admin or Seller.']}, status=status.HTTP_400_BAD_REQUEST)
        details, errors = self._member_details(request.data, member)
        if errors:
            return Response(errors, status=status.HTTP_400_BAD_REQUEST)
        loses_admin = member.role == 'admin' and member.is_active and (role != 'admin' or not is_active)
        with transaction.atomic():
            if loses_admin and not vendor.members.filter(role='admin', is_active=True).exclude(pk=member.pk).exists():
                return Response(
                    {'detail': 'A shop needs at least one active admin. Make someone else an admin first.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if details.get('email', member.email) != member.email:
                # To the old address: its owner should know, whoever asked for it
                notify(member, 'Your sign-in email was changed',
                       f"An administrator changed the email you sign in with to {details['email']}.")
            for field, value in details.items():
                setattr(member, field, value)
            member.role = role
            member.is_active = bool(is_active)
            member.save(update_fields=['role', 'is_active', *details])
        return Response(UserDetailSerializer(member, context={'request': request}).data)

    @staticmethod
    def _member_details(data, member):
        """The name, email and phone that were sent, tidied, and what is wrong with them."""
        details = {f: str(data[f] or '').strip() for f in ('first_name', 'last_name', 'email', 'phone') if f in data}
        errors = {}
        if details.get('first_name') == '':
            errors['first_name'] = ['Enter a first name.']
        if 'email' in details:
            details['email'] = details['email'].lower()
            try:
                validate_email(details['email'])
            except DjangoValidationError:
                errors['email'] = ['Enter a valid email address.']
            else:
                if User.objects.filter(email__iexact=details['email']).exclude(pk=member.pk).exists():
                    errors['email'] = ['An account with this email already exists.']
        for field in details:
            longest = User._meta.get_field(field).max_length
            if field not in errors and len(details[field]) > longest:
                errors[field] = [f'Use at most {longest} characters.']
        return details, errors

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
        set_new_password(member, password, by_admin=True)
        return Response({'detail': f'Password changed for {member.get_full_name() or member.email}.'})


class PlatformUserSerializer(serializers.ModelSerializer):
    vendor = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ['id', 'email', 'first_name', 'last_name', 'phone', 'role', 'is_active', 'date_joined', 'last_login', 'vendor']

    def get_vendor(self, user):
        return user.vendor and {'id': user.vendor_id, 'name': user.vendor.name, 'is_active': user.vendor.is_active}


class PlatformUserList(generics.ListAPIView):
    """
    Platform admins: everyone who can sign in, in every shop. ?role=, ?is_active=true|false, ?search=
    They are changed through their shop (members above). Platform admins are listed, but not changed here.
    """
    permission_classes = [IsPlatformAdmin]
    serializer_class = PlatformUserSerializer
    queryset = User.objects.select_related('vendor')
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = ['role', 'is_active']
    search_fields = ['first_name', 'last_name', 'email', 'phone', 'vendor__name']
    ordering_fields = ['date_joined', 'last_login', 'first_name']
    ordering = ['-date_joined']


class PlatformUserDetailSerializer(PlatformUserSerializer):
    sales = serializers.SerializerMethodField()

    class Meta(PlatformUserSerializer.Meta):
        fields = [*PlatformUserSerializer.Meta.fields, 'address', 'two_factor', 'sales']

    def get_sales(self, user):
        """How they sell. The shop's profit and its customers' names are the shop's own business."""
        if not user.vendor_id:
            return None
        found = member_insights(user)
        totals = ('revenue', 'sales_count', 'average_sale', 'units_sold', 'last_sale', 'month_revenue')
        return {
            'totals': {key: found['totals'][key] for key in totals},
            'trend': found['trend'],
            'recent': [{k: v for k, v in sale.items() if k != 'customer'} for sale in found['recent_sales']],
        }


class PlatformUserDetail(generics.RetrieveAPIView):
    """Platform admins: one user, with how they sell."""
    permission_classes = [IsPlatformAdmin]
    serializer_class = PlatformUserDetailSerializer
    queryset = User.objects.select_related('vendor')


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
