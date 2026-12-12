from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import viewsets, permissions, filters
from rest_framework.decorators import action
from rest_framework.response import Response
from .models import Category
from .serializers import CategorySerializer
from apps.core.permissions import IsAdminUser
from apps.core.tenancy import VendorScopedMixin


class CategoryViewSet(VendorScopedMixin, viewsets.ModelViewSet):
    queryset = Category.objects.all()
    serializer_class = CategorySerializer
    permission_classes = [permissions.IsAuthenticated]
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = ['is_active']
    search_fields = ['name']
    ordering_fields = ['sort_order', 'name']
    ordering = ['sort_order', 'name']

    def get_permissions(self):
        if self.action in ['create', 'update', 'partial_update', 'destroy', 'insights']:
            permission_classes = [permissions.IsAuthenticated, IsAdminUser]
        else:
            permission_classes = [permissions.IsAuthenticated]
        return [permission() for permission in permission_classes]

    @action(detail=True, methods=['get'])
    def insights(self, request, pk=None):
        """Admin view of one category: stock position, sales totals, 30-day trend and its products."""
        from datetime import timedelta
        from django.db.models import Count, DecimalField, ExpressionWrapper, F, Max, Q, Sum
        from django.db.models.functions import Coalesce, TruncDate
        from django.utils import timezone
        from apps.products.models import Product
        from apps.sales.models import SaleItem

        category = self.get_object()
        money = DecimalField(max_digits=16, decimal_places=2)
        products = Product.objects.filter(category=category, vendor_id=category.vendor_id)

        stock = products.aggregate(
            count=Count('id'),
            active=Count('id', filter=Q(is_active=True)),
            units=Coalesce(Sum('stock'), 0),
            value=Coalesce(Sum(ExpressionWrapper(F('price') * F('stock'), output_field=money)), 0, output_field=money),
            cost=Coalesce(Sum(ExpressionWrapper(F('cost_price') * F('stock'), output_field=money)), 0, output_field=money),
            out=Count('id', filter=Q(stock__lte=0)),
            low=Count('id', filter=Q(stock__gt=0, stock__lte=F('min_stock'))),
        )

        items = SaleItem.objects.filter(product__category=category, sale__status='completed')
        cost = ExpressionWrapper(F('quantity') * Coalesce(F('unit_cost'), F('product__cost_price')), output_field=money)
        sold = items.aggregate(
            units=Coalesce(Sum('quantity'), 0),
            revenue=Coalesce(Sum('total_price', output_field=money), 0, output_field=money),
            cost=Coalesce(Sum(cost), 0, output_field=money),
            sales=Count('sale', distinct=True),
            last=Max('sale__created_at'),
        )
        revenue, cogs = float(sold['revenue']), float(sold['cost'])

        today = timezone.localdate()
        start = today - timedelta(days=29)
        by_day = {
            r['d']: (float(r['rev'] or 0), r['qty'] or 0)
            for r in items.filter(sale__created_at__date__gte=start)
            .annotate(d=TruncDate('sale__created_at')).values('d')
            .annotate(rev=Sum('total_price'), qty=Sum('quantity'))
        }
        trend = []
        for i in range(30):
            d = start + timedelta(days=i)
            rev, qty = by_day.get(d, (0.0, 0))
            trend.append({'period': d.isoformat(), 'revenue': rev, 'count': qty})

        top_products = [
            {'product_id': r['product_id'], 'name': r['product__name'], 'units': r['units'], 'revenue': float(r['rev'] or 0)}
            for r in items.values('product_id', 'product__name')
            .annotate(units=Sum('quantity'), rev=Sum('total_price'))
            .order_by('-rev')[:5]
        ]
        # Lowest stock first, so anything that needs reordering is at the top
        listing = [
            {
                'id': p.id,
                'name': p.name,
                'sku': p.sku,
                'price': float(p.price),
                'stock': p.stock,
                'min_stock': p.min_stock,
                'unit': p.unit,
                'is_active': p.is_active,
            }
            for p in products.order_by('stock', 'name')[:12]
        ]
        subcategories = list(Category.objects.filter(parent=category, vendor_id=category.vendor_id).values('id', 'name'))

        return Response({
            'parent': {'id': category.parent_id, 'name': category.parent.name} if category.parent_id else None,
            'subcategories': subcategories,
            'stock': {
                'products': stock['count'],
                'active_products': stock['active'],
                'units': stock['units'],
                'stock_value': float(stock['value']),
                'cost_value': float(stock['cost']),
                'low_stock': stock['low'],
                'out_of_stock': stock['out'],
                'in_stock': stock['count'] - stock['low'] - stock['out'],
            },
            'sales': {
                'units_sold': sold['units'],
                'revenue': revenue,
                'gross_profit': revenue - cogs,
                'sales_count': sold['sales'],
                'last_sold': sold['last'].isoformat() if sold['last'] else None,
            },
            'trend': trend,
            'top_products': top_products,
            'products': listing,
        })

