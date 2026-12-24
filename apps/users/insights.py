"""How one team member is selling, for their shop's page about them and for platform admins."""
from datetime import timedelta

from django.db.models import Count, DecimalField, ExpressionWrapper, F, Max, Sum
from django.db.models.functions import Coalesce, TruncDate
from django.utils import timezone

from apps.sales.models import Sale, SaleItem


def member_insights(member):
    """Sales totals, 30-day trend, best sellers and recent sales."""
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
    return {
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
    }
