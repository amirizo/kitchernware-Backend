from rest_framework import permissions, status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response
from django.db.models import Sum, Count, F, Avg
from apps.sales.models import Sale
from apps.products.models import Product
from apps.users.models import User
from apps.core.permissions import IsAdminUser


@api_view(['GET'])
@permission_classes([permissions.IsAuthenticated, IsAdminUser])
def dashboard_stats(request):
    """Get dashboard statistics"""
    sales = Sale.objects.filter(status='completed')
    products = Product.objects.all()

    stats = {
        'total_revenue': float(sales.aggregate(total=Sum('total'))['total'] or 0),
        'total_sales': sales.count(),
        'average_sale_value': float(sales.aggregate(avg=Avg('total'))['avg'] or 0),
        'total_products': products.count(),
        'low_stock_count': products.filter(stock__lte=F('min_stock')).count(),
        'out_of_stock_count': products.filter(stock=0).count(),
        'total_sellers': User.objects.filter(role='seller').count(),
    }
    return Response(stats)


@api_view(['GET'])
@permission_classes([permissions.IsAuthenticated, IsAdminUser])
def sales_report(request):
    """Get detailed sales report"""
    start_date = request.query_params.get('start_date')
    end_date = request.query_params.get('end_date')

    sales = Sale.objects.filter(status='completed')

    if start_date:
        from datetime import datetime
        sales = sales.filter(created_at__gte=datetime.fromisoformat(start_date))
    if end_date:
        from datetime import datetime
        sales = sales.filter(created_at__lte=datetime.fromisoformat(end_date))

    report = {
        'total_sales': sales.count(),
        'total_revenue': float(sales.aggregate(total=Sum('total'))['total'] or 0),
        'average_sale': float(sales.aggregate(avg=Avg('total'))['avg'] or 0),
        'total_items_sold': sum([item.quantity for sale in sales for item in sale.items.all()]),
    }
    return Response(report)


@api_view(['GET'])
@permission_classes([permissions.IsAuthenticated, IsAdminUser])
def seller_performance(request):
    """Get seller performance report"""
    sellers = User.objects.filter(role='seller')
    sellers_data = []

    for seller in sellers:
        sales = Sale.objects.filter(seller=seller, status='completed')
        sellers_data.append({
            'id': seller.id,
            'name': seller.get_full_name(),
            'email': seller.email,
            'total_sales': sales.count(),
            'total_revenue': float(sales.aggregate(total=Sum('total'))['total'] or 0),
            'average_sale': float(sales.aggregate(avg=Avg('total'))['avg'] or 0),
        })

    return Response(sellers_data)


@api_view(['GET'])
@permission_classes([permissions.IsAuthenticated, IsAdminUser])
def inventory_report(request):
    """Get inventory report"""
    products = Product.objects.all()

    report = {
        'total_products': products.count(),
        'low_stock_products': products.filter(stock__lte=F('min_stock')).count(),
        'out_of_stock_products': products.filter(stock=0).count(),
        'total_inventory_value': float(sum(p.price * p.stock for p in products)),
        'total_inventory_cost': float(sum(p.cost_price * p.stock for p in products)),
    }
    return Response(report)
