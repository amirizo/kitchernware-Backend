from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import viewsets, permissions, status
from rest_framework.decorators import action
from rest_framework.response import Response
from .models import User
from .serializers import UserSerializer, UserDetailSerializer, UserCreateUpdateSerializer, OwnProfileSerializer
from apps.core.permissions import IsAdminUser
from apps.core.tenancy import VendorScopedMixin


class UserViewSet(VendorScopedMixin, viewsets.ModelViewSet):
    """A shop's team. Administrators see and manage only their own shop's members."""
    queryset = User.objects.select_related('vendor')
    permission_classes = [permissions.IsAuthenticated]
    filterset_fields = ['role', 'is_active']
    search_fields = ['first_name', 'last_name', 'username', 'email', 'phone', 'employee_id']
    ordering_fields = ['date_joined', 'first_name', 'last_name', 'email']

    def get_serializer_class(self):
        if self.action in ['create', 'update', 'partial_update']:
            return UserCreateUpdateSerializer
        elif self.action == 'retrieve':
            return UserDetailSerializer
        return UserSerializer

    def get_permissions(self):
        # Editing someone else's account (role, pay, status) is for shop administrators only;
        # people edit themselves through update_profile
        if self.action in ['create', 'destroy', 'list', 'retrieve', 'insights', 'update', 'partial_update', 'sellers',
                           'reset_password']:
            permission_classes = [IsAdminUser]
        else:
            permission_classes = [permissions.IsAuthenticated]
        return [permission() for permission in permission_classes]

    @action(detail=False, methods=['get'])
    def me(self, request):
        serializer = UserDetailSerializer(request.user)
        return Response(serializer.data)

    @action(detail=False, methods=['put'])
    def update_profile(self, request):
        serializer = OwnProfileSerializer(request.user, data=request.data, partial=True)
        if serializer.is_valid():
            serializer.save()
            return Response(UserDetailSerializer(request.user).data)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    @action(detail=False, methods=['post'])
    def change_password(self, request):
        user = request.user
        old_password = request.data.get('old_password')
        new_password = request.data.get('new_password')

        if not user.check_password(old_password):
            return Response({'detail': 'Old password is incorrect'}, status=status.HTTP_400_BAD_REQUEST)

        user.set_password(new_password)
        user.save()
        return Response({'detail': 'Password changed successfully'})

    @action(detail=True, methods=['post'])
    def reset_password(self, request, pk=None):
        """A shop administrator sets a new password for a member of their own shop (e.g. one who
        forgot theirs). Their own password is changed from the profile, which asks for the old one."""
        member = self.get_object()  # only members of the admin's own shop are found
        if member.pk == request.user.pk:
            return Response({'detail': 'Change your own password from your profile.'},
                            status=status.HTTP_400_BAD_REQUEST)
        new_password = request.data.get('new_password') or ''
        try:
            validate_password(new_password, user=member)
        except DjangoValidationError as e:
            return Response({'new_password': list(e.messages)}, status=status.HTTP_400_BAD_REQUEST)
        member.set_password(new_password)
        member.save(update_fields=['password'])
        return Response({'detail': 'Password reset.'})

    @action(detail=False, methods=['get'])
    def sellers(self, request):
        sellers = self.get_queryset().filter(role='seller')
        serializer = UserDetailSerializer(sellers, many=True)
        return Response(serializer.data)

    @action(detail=True, methods=['get'])
    def insights(self, request, pk=None):
        """Admin view of one team member: sales totals, 30-day trend, best sellers and recent sales."""
        from datetime import timedelta
        from django.db.models import Count, DecimalField, ExpressionWrapper, F, Max, Sum
        from django.db.models.functions import Coalesce, TruncDate
        from django.utils import timezone
        from apps.sales.models import Sale, SaleItem

        member = self.get_object()
        money = DecimalField(max_digits=14, decimal_places=2)

        sales = Sale.objects.filter(seller=member, status='completed')
        agg = sales.aggregate(
            revenue=Coalesce(Sum('total'), 0, output_field=money),
            discount=Coalesce(Sum('discount'), 0, output_field=money),
            count=Count('id'),
            last=Max('created_at'),
        )
        items = SaleItem.objects.filter(sale__in=sales)
        cost = ExpressionWrapper(F('quantity') * Coalesce(F('unit_cost'), F('product__cost_price')), output_field=money)
        item_agg = items.aggregate(
            units=Coalesce(Sum('quantity'), 0),
            item_revenue=Coalesce(Sum('total_price', output_field=money), 0, output_field=money),
            cost=Coalesce(Sum(cost), 0, output_field=money),
        )
        revenue = float(agg['revenue'])
        rate = float(member.commission_rate or 0)

        today = timezone.localdate()
        start = today - timedelta(days=29)
        by_day = {
            r['d']: (float(r['rev'] or 0), r['n'])
            for r in sales.filter(created_at__date__gte=start)
            .annotate(d=TruncDate('created_at')).values('d')
            .annotate(rev=Sum('total'), n=Count('id'))
        }
        trend = []
        for i in range(30):
            d = start + timedelta(days=i)
            rev, n = by_day.get(d, (0.0, 0))
            trend.append({'period': d.isoformat(), 'revenue': rev, 'count': n})

        month_start = today.replace(day=1)
        month = sales.filter(created_at__date__gte=month_start).aggregate(
            revenue=Coalesce(Sum('total'), 0, output_field=money), count=Count('id')
        )

        top_products = [
            {'product_id': r['product_id'], 'name': r['product__name'], 'units': r['units'], 'revenue': float(r['rev'] or 0)}
            for r in items.values('product_id', 'product__name')
            .annotate(units=Sum('quantity'), rev=Sum('total_price'))
            .order_by('-rev')[:5]
        ]
        recent_sales = [
            {
                'id': s.id,
                'date': s.created_at.isoformat(),
                'receipt': s.receipt_number,
                'items': s.item_count,
                'total': float(s.total),
                'payment_method': s.get_payment_method_display(),
                'status': s.status,
                'customer': s.customer_name,
            }
            for s in Sale.objects.filter(seller=member)
            .annotate(item_count=Coalesce(Sum('items__quantity'), 0))
            .order_by('-created_at')[:8]
        ]
        return Response({
            'totals': {
                'revenue': revenue,
                'sales_count': agg['count'],
                'average_sale': revenue / agg['count'] if agg['count'] else 0,
                'units_sold': item_agg['units'],
                'gross_profit': float(item_agg['item_revenue']) - float(item_agg['cost']),
                'discounts': float(agg['discount']),
                'commission': revenue * rate / 100,
                'commission_rate': rate,
                'last_sale': agg['last'].isoformat() if agg['last'] else None,
                'month_revenue': float(month['revenue']),
                'month_sales': month['count'],
            },
            'trend': trend,
            'top_products': top_products,
            'recent_sales': recent_sales,
        })

