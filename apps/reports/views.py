from rest_framework import permissions, status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response
from django.http import HttpResponse
from django.db.models import Sum, Count, F, Avg, Q
from django.utils import timezone
from datetime import datetime, timedelta
import csv
import json
from apps.sales.models import Sale, SaleItem
from apps.products.models import Product
from apps.users.models import User
from apps.core.permissions import IsAdminUser
from apps.core.tenancy import current_vendor
from apps.vendors.money import ShopMoney
from django.db.models.functions import TruncDate, TruncMonth, TruncWeek
from datetime import date


def _parse_day(value):
    """Accepts 'YYYY-MM-DD' or an ISO datetime; returns a date or raises ValueError."""
    value = (value or '').strip()
    if not value:
        return None
    return datetime.fromisoformat(value).date() if 'T' in value else date.fromisoformat(value)


def _filter_dates(qs, start, end, field='created_at'):
    """Inclusive on both days (an end date of the 5th includes sales made on the 5th)."""
    if start:
        qs = qs.filter(**{f'{field}__date__gte': start})
    if end:
        qs = qs.filter(**{f'{field}__date__lte': end})
    return qs


def _trend(sales, start, end, period='daily'):
    """Revenue and sale count per day / week / month, with empty periods filled in as 0."""
    trunc = {'weekly': TruncWeek, 'monthly': TruncMonth}.get(period, TruncDate)
    rows = sales.annotate(p=trunc('created_at')).values('p').annotate(revenue=Sum('total'), count=Count('id'))
    found = {}
    for r in rows:
        key = r['p'].date() if hasattr(r['p'], 'date') and callable(r['p'].date) else r['p']
        found[key] = (float(r['revenue'] or 0), r['count'])
    if not found and not (start and end):
        return []
    first = start or min(found)
    last = end or max(found)

    def align(d):
        if period == 'weekly':
            return d - timedelta(days=d.weekday())
        if period == 'monthly':
            return d.replace(day=1)
        return d

    def step(d):
        if period == 'weekly':
            return d + timedelta(days=7)
        if period == 'monthly':
            return (d.replace(day=28) + timedelta(days=4)).replace(day=1)
        return d + timedelta(days=1)

    out, cur, last = [], align(first), align(last)
    while cur <= last and len(out) < 400:
        revenue, count = found.get(cur, (0.0, 0))
        out.append({'period': cur.isoformat(), 'revenue': revenue, 'count': count})
        cur = step(cur)
    return out


@api_view(['GET'])
@permission_classes([permissions.IsAuthenticated, IsAdminUser])
def dashboard_stats(request):
    """Get enhanced dashboard statistics"""
    vendor = current_vendor(request)
    all_sales = Sale.objects.filter(vendor=vendor)
    completed_sales = all_sales.filter(status='completed')
    products = Product.objects.filter(vendor=vendor, is_active=True)  # archived ones are left out

    # Sales by status
    sales_by_status = {}
    for status, _ in Sale.STATUS_CHOICES:
        count = all_sales.filter(status=status).count()
        revenue = float(all_sales.filter(status=status).aggregate(total=Sum('total'))['total'] or 0)
        sales_by_status[status] = {
            'count': count,
            'revenue': revenue
        }

    # Enhanced statistics
    stats = {
        'total_revenue': float(completed_sales.aggregate(total=Sum('total'))['total'] or 0),
        'total_sales': completed_sales.count(),
        'average_sale_value': float(completed_sales.aggregate(avg=Avg('total'))['avg'] or 0),
        'total_products': products.count(),
        'low_stock_count': products.filter(stock__lte=F('min_stock')).count(),
        'out_of_stock_count': products.filter(stock=0).count(),
        'total_sellers': User.objects.filter(role='seller', vendor=vendor).count(),
        'sales_by_status': sales_by_status,
        'inventory_summary': {
            'total_stock_value': float(sum(p.price * p.stock for p in products)),
            'total_cost_value': float(sum(p.cost_price * p.stock for p in products)),
            'potential_profit': float(sum((p.price - p.cost_price) * p.stock for p in products)),
        }
    }
    today = timezone.localdate()
    # Today's takings in the shop's time zone, with yesterday for comparison
    todays = _filter_dates(completed_sales, today, today)
    yesterday = today - timedelta(days=1)
    stats['today'] = {
        'date': today.isoformat(),
        'revenue': float(todays.aggregate(total=Sum('total'))['total'] or 0),
        'sales': todays.count(),
        'yesterday_revenue': float(
            _filter_dates(completed_sales, yesterday, yesterday).aggregate(total=Sum('total'))['total'] or 0
        ),
    }
    start = today - timedelta(days=29)
    stats['revenue_trend'] = _trend(_filter_dates(completed_sales, start, today), start, today, 'daily')
    low = products.filter(stock__gt=0, stock__lte=F('min_stock')).count()
    out = products.filter(stock__lte=0).count()
    stats['stock_health'] = {'in_stock': products.count() - low - out, 'low_stock': low, 'out_of_stock': out}
    return Response(stats)


@api_view(['GET'])
@permission_classes([permissions.IsAuthenticated, IsAdminUser])
def sales_report(request):
    """Get detailed sales report with summary"""
    vendor = current_vendor(request)
    start_date = request.query_params.get('start_date')
    end_date = request.query_params.get('end_date')
    export_format = request.query_params.get('format')
    period = request.query_params.get('period', 'daily')
    seller_id = request.query_params.get('seller_id')

    try:
        start, end = _parse_day(start_date), _parse_day(end_date)
    except ValueError:
        return Response({'error': 'Invalid date. Use YYYY-MM-DD.'}, status=400)

    all_sales = _filter_dates(Sale.objects.filter(vendor=vendor), start, end)
    if seller_id:
        all_sales = all_sales.filter(seller_id=seller_id)
    sales = all_sales.filter(status='completed')

    # Sales Summary
    summary = {
        'total_sales': sales.count(),
        'total_revenue': float(sales.aggregate(total=Sum('total'))['total'] or 0),
        'total_subtotal': float(sales.aggregate(total=Sum('subtotal'))['total'] or 0),
        'total_tax': float(sales.aggregate(total=Sum('tax'))['total'] or 0),
        'total_discount': float(sales.aggregate(total=Sum('discount'))['total'] or 0),
        'average_sale': float(sales.aggregate(avg=Avg('total'))['avg'] or 0),
        'total_items_sold': sum([item.quantity for sale in sales for item in sale.items.all()]),
        'payment_methods': {
            row['payment_method']: {'count': row['count'], 'amount': float(row['amount'] or 0)}
            for row in sales.values('payment_method').annotate(count=Count('id'), amount=Sum('total'))
        }
    }

    # Sales by status breakdown
    status_breakdown = {}

    for status, status_label in Sale.STATUS_CHOICES:
        status_sales = all_sales.filter(status=status)
        status_breakdown[status] = {
            'count': status_sales.count(),
            'revenue': float(status_sales.aggregate(total=Sum('total'))['total'] or 0)
        }

    # Top performing products
    top_products = SaleItem.objects.filter(sale__in=sales).values(
        'product__name', 'product__sku'
    ).annotate(
        total_quantity=Sum('quantity'),
        total_revenue=Sum('total_price'),
        sale_count=Count('sale', distinct=True)
    ).order_by('-total_revenue')[:10]

    report = {
        'summary': summary,
        'status_breakdown': status_breakdown,
        'top_products': list(top_products),
        'trend': _trend(sales, start, end, period),
        'period': period,
        'date_range': {
            'start_date': start_date,
            'end_date': end_date
        }
    }

    # Handle export - CSV only
    if export_format:
        if export_format.lower() == 'csv':
            return _export_sales_data(sales, export_format, report, ShopMoney(vendor))
        else:
            return Response({'error': 'Only CSV export format is supported.'}, status=400)
    
    return Response(report)


@api_view(['GET'])
@permission_classes([permissions.IsAuthenticated, IsAdminUser])
def seller_performance(request):
    """Get enhanced seller performance report with ranking"""
    vendor = current_vendor(request)
    export_format = request.query_params.get('format')
    
    try:
        start = _parse_day(request.query_params.get('start_date'))
        end = _parse_day(request.query_params.get('end_date'))
    except ValueError:
        return Response({'error': 'Invalid date. Use YYYY-MM-DD.'}, status=400)

    # Everyone who sells: sellers, plus administrators who have rung up sales at the till
    sellers = User.objects.filter(vendor=vendor).filter(
        Q(role='seller') | Q(role='admin', sales__isnull=False)
    ).distinct()
    sellers_data = []

    for seller in sellers:
        sales = _filter_dates(Sale.objects.filter(seller=seller, status='completed'), start, end).order_by('-created_at')
        total_revenue = float(sales.aggregate(total=Sum('total'))['total'] or 0)
        total_sales = sales.count()
        avg_sale = float(sales.aggregate(avg=Avg('total'))['avg'] or 0)
        
        # Individual performance metrics
        total_items_sold = sum([item.quantity for sale in sales for item in sale.items.all()])
        total_commission = 0
        if seller.commission_rate and total_revenue:
            total_commission = float(total_revenue * float(seller.commission_rate) / 100)
        
        # Performance scores (simple scoring system)
        performance_score = (total_revenue * 0.4) + (total_sales * 0.3) + (avg_sale * 0.3)
        
        sellers_data.append({
            'id': seller.id,
            'name': seller.get_full_name() or seller.email,
            'email': seller.email,
            'role': seller.role,
            'employee_id': seller.employee_id,
            'department': seller.department,
            'total_sales': total_sales,
            'total_revenue': total_revenue,
            'average_sale': avg_sale,
            'total_items_sold': total_items_sold,
            'commission_rate': float(seller.commission_rate) if seller.commission_rate else 0,
            'estimated_commission': total_commission,
            'performance_score': performance_score,
            'last_sale': sales.first().created_at.isoformat() if sales.exists() else None
        })

    # Sort by performance score and add ranking
    sellers_data.sort(key=lambda x: x['performance_score'], reverse=True)
    for i, seller in enumerate(sellers_data, 1):
        seller['rank'] = i

    # Performance summary
    total_sellers = len(sellers_data)
    active_sellers = len([s for s in sellers_data if s['total_sales'] > 0])
    total_performance_revenue = sum(s['total_revenue'] for s in sellers_data)
    
    performance_summary = {
        'total_sellers': total_sellers,
        'active_sellers': active_sellers,
        'inactive_sellers': total_sellers - active_sellers,
        'total_revenue_generated': total_performance_revenue,
        'average_revenue_per_seller': total_performance_revenue / total_sellers if total_sellers > 0 else 0,
        'top_performer': sellers_data[0] if sellers_data else None,
        'performance_rankings': f"{active_sellers} active sellers"
    }

    result = {
        'summary': performance_summary,
        'sellers': sellers_data
    }

    # Handle export - CSV only
    if export_format:
        if export_format.lower() == 'csv':
            return _export_seller_performance(sellers_data, export_format, performance_summary, ShopMoney(vendor))
        else:
            return Response({'error': 'Only CSV export format is supported.'}, status=400)
    
    return Response(result)


@api_view(['GET'])
@permission_classes([permissions.IsAuthenticated, IsAdminUser])
def inventory_report(request):
    """Get enhanced inventory report with financial metrics"""
    vendor = current_vendor(request)
    export_format = request.query_params.get('format')
    
    products = Product.objects.filter(vendor=vendor, is_active=True)  # archived ones are left out
    
    # Calculate financial metrics
    total_stock_value = float(sum(p.price * p.stock for p in products))
    total_cost_value = float(sum(p.cost_price * p.stock for p in products))
    potential_profit = total_stock_value - total_cost_value
    
    # Stock status analysis
    low_stock_products = products.filter(stock__lte=F('min_stock'))
    out_of_stock_products = products.filter(stock=0)
    overstocked_products = products.filter(max_stock__isnull=False).filter(stock__gt=F('max_stock'))
    
    # Category breakdown
    from django.db.models import Sum as DbSum
    category_breakdown = products.values('category__name').annotate(
        product_count=Count('id'),
        total_stock=DbSum('stock'),
        stock_value=DbSum(F('price') * F('stock')),
        cost_value=DbSum(F('cost_price') * F('stock'))
    ).order_by('-stock_value')
    
    # Top value products
    top_value_products = [
        {
            'name': p.name,
            'sku': p.sku,
            'stock': p.stock,
            'unit_price': float(p.price),
            'stock_value': float(p.price * p.stock),
            'profit_margin': p.profit_margin
        } for p in products.annotate(value=F('price') * F('stock')).order_by('-value')[:10]
    ]
    
    report = {
        'summary': {
            'total_products': products.count(),
            'low_stock_products': low_stock_products.count(),
            'out_of_stock_products': out_of_stock_products.count(),
            'overstocked_products': overstocked_products.count(),
            'stock_value': total_stock_value,
            'cost_value': total_cost_value,
            'potential_profit': potential_profit,
            'profit_margin_percentage': (potential_profit / total_cost_value * 100) if total_cost_value > 0 else 0,
            'turnover_ratio': 'N/A'  # Would need sales data over time
        },
        'category_breakdown': list(category_breakdown),
        'stock_alerts': {
            'low_stock': [
                {
                    'name': p.name,
                    'sku': p.sku,
                    'current_stock': p.stock,
                    'min_stock': p.min_stock,
                    'status': 'critical' if p.stock == 0 else 'warning'
                } for p in low_stock_products[:20]
            ]
        },
        'top_value_products': top_value_products
    }
    
    # Handle export - CSV only
    if export_format:
        if export_format.lower() == 'csv':
            return _export_inventory_report(products, export_format, report, ShopMoney(vendor))
        else:
            return Response({'error': 'Only CSV export format is supported.'}, status=400)
    
    return Response(report)


@api_view(['GET'])
@permission_classes([permissions.IsAuthenticated, IsAdminUser])
def export_sales_report(request):
    """Export sales report as CSV"""
    vendor = current_vendor(request)
    start_date = request.query_params.get('start_date')
    end_date = request.query_params.get('end_date')
    
    # Build queryset
    sales = Sale.objects.filter(vendor=vendor, status='completed').select_related('seller').prefetch_related('items__product')
    
    if start_date:
        try:
            start_dt = datetime.fromisoformat(start_date)
            sales = sales.filter(created_at__gte=start_dt)
        except ValueError:
            return Response({'error': 'Invalid start_date format. Use ISO format.'}, status=400)
    
    if end_date:
        try:
            end_dt = datetime.fromisoformat(end_date)
            sales = sales.filter(created_at__lte=end_dt)
        except ValueError:
            return Response({'error': 'Invalid end_date format. Use ISO format.'}, status=400)
    
    return _export_sales_csv(sales, ShopMoney(vendor))


def _export_sales_csv(sales, money):
    """Export sales as CSV"""
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = f'attachment; filename="sales_report_{timezone.now().strftime("%Y%m%d_%H%M")}.csv"'
    
    writer = csv.writer(response)
    
    # Write header
    writer.writerow([
        'Receipt Number', 'Date', 'Seller', 'Customer', 'Customer Phone',
        'Subtotal', 'Tax', 'Discount', f'Total ({money.code})', 'Payment Method', 'Status',
        'Items Count', 'Notes'
    ])
    
    # Write data
    for sale in sales:
        writer.writerow([
            sale.receipt_number,
            sale.created_at.strftime('%Y-%m-%d %H:%M:%S'),
            sale.seller.get_full_name(),
            sale.customer_name or 'N/A',
            sale.customer_phone or 'N/A',
            str(money.show(sale.subtotal)),
            str(money.show(sale.tax)),
            str(money.show(sale.discount)),
            str(money.show(sale.total)),
            sale.payment_method,
            sale.status,
            sale.items.count(),
            sale.notes or ''
        ])
    
    return response


@api_view(['GET'])
@permission_classes([permissions.IsAuthenticated, IsAdminUser])
def export_products_report(request):
    """Export products/inventory report as CSV"""
    vendor = current_vendor(request)
    products = Product.objects.filter(vendor=vendor, is_active=True).select_related('category', 'supplier')
    return _export_products_csv(products, ShopMoney(vendor))


def _export_products_csv(products, money):
    """Export products as CSV"""
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = f'attachment; filename="products_report_{timezone.now().strftime("%Y%m%d_%H%M")}.csv"'
    
    writer = csv.writer(response)
    
    # Write header
    writer.writerow([
        'SKU', 'Name', 'Category', f'Price ({money.code})', f'Cost Price ({money.code})', 'Stock', 'Min Stock',
        'Unit', 'Brand', 'Supplier', 'Material', 'Weight', 'Profit Margin',
        'Stock Status', 'Inventory Value', 'Created Date'
    ])
    
    # Write data
    for product in products:
        stock_status = 'Out of Stock' if product.stock == 0 else ('Low Stock' if product.stock <= product.min_stock else 'In Stock')
        inventory_value = product.price * product.stock
        
        writer.writerow([
            product.sku,
            product.name,
            product.category.name if product.category else 'N/A',
            str(money.show(product.price)),
            str(money.show(product.cost_price)),
            product.stock,
            product.min_stock,
            product.unit,
            product.brand or 'N/A',
            product.supplier.name if product.supplier else 'N/A',
            product.material or 'N/A',
            str(product.weight) if product.weight else 'N/A',
            f"{product.profit_margin:.2f}%" if hasattr(product, 'profit_margin') else 'N/A',
            stock_status,
            str(money.show(inventory_value)),
            product.created_at.strftime('%Y-%m-%d')
        ])
    
    return response


@api_view(['GET'])
@permission_classes([permissions.IsAuthenticated, IsAdminUser])
def export_users_report(request):
    """Export users report as CSV"""
    vendor = current_vendor(request)
    role_filter = request.query_params.get('role')
    
    users = User.objects.filter(vendor=vendor)
    if role_filter:
        users = users.filter(role=role_filter)
    
    return _export_users_csv(users, ShopMoney(vendor))


def _export_users_csv(users, money):
    """Export users as CSV"""
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = f'attachment; filename="users_report_{timezone.now().strftime("%Y%m%d_%H%M")}.csv"'
    
    writer = csv.writer(response)
    
    # Write header
    writer.writerow([
        'ID', 'Username', 'Email', 'First Name', 'Last Name', 'Role', 
        'Phone', 'Employee ID', 'Department', 'Salary', 'Commission Rate',
        'Is Active', 'Date Joined', 'Last Login'
    ])
    
    # Write data
    for user in users:
        writer.writerow([
            user.id,
            user.username,
            user.email,
            user.first_name,
            user.last_name,
            user.role,
            user.phone or 'N/A',
            user.employee_id or 'N/A',
            user.department or 'N/A',
            str(money.show(user.salary)) if user.salary else 'N/A',
            str(user.commission_rate) if user.commission_rate else 'N/A',
            'Yes' if user.is_active else 'No',
            user.date_joined.strftime('%Y-%m-%d'),
            user.last_login.strftime('%Y-%m-%d %H:%M:%S') if user.last_login else 'Never'
        ])
    
    return response


def _export_sales_data(sales, format_type, report_data, money):
    """Export sales data with summary - CSV only"""
    if format_type.lower() != 'csv':
        return Response({'error': 'Only CSV export format is supported.'}, status=400)
    
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = f'attachment; filename="sales_report_{timezone.now().strftime("%Y%m%d_%H%M")}.csv"'
    
    writer = csv.writer(response)
    
    # Write summary header
    writer.writerow(['SALES REPORT SUMMARY'])
    writer.writerow(['Total Sales', report_data['summary']['total_sales']])
    writer.writerow(['Total Revenue', money.text(report_data['summary']['total_revenue'])])
    writer.writerow(['Average Sale', money.text(report_data['summary']['average_sale'])])
    writer.writerow(['Total Items Sold', report_data['summary']['total_items_sold']])
    writer.writerow([])  # Empty row
    
    # Write detailed data header
    writer.writerow(['DETAILED SALES DATA'])
    writer.writerow([
        'Receipt Number', 'Date', 'Seller', 'Customer', 'Customer Phone',
        'Subtotal', 'Tax', 'Discount', f'Total ({money.code})', 'Payment Method', 'Status', 'Items Count'
    ])
    
    # Write sales data
    for sale in sales.select_related('seller').prefetch_related('items'):
        writer.writerow([
            sale.receipt_number,
            sale.created_at.strftime('%Y-%m-%d %H:%M:%S'),
            sale.seller.get_full_name(),
            sale.customer_name or 'N/A',
            sale.customer_phone or 'N/A',
            str(money.show(sale.subtotal)),
            str(money.show(sale.tax)),
            str(money.show(sale.discount)),
            str(money.show(sale.total)),
            sale.payment_method,
            sale.status,
            sale.items.count()
        ])
    
    return response


def _export_seller_performance(sellers_data, format_type, summary, money):
    """Export seller performance data - CSV only"""
    if format_type.lower() != 'csv':
        return Response({'error': 'Only CSV export format is supported.'}, status=400)
    
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = f'attachment; filename="seller_performance_{timezone.now().strftime("%Y%m%d_%H%M")}.csv"'
    
    writer = csv.writer(response)
    
    # Write summary
    writer.writerow(['SELLER PERFORMANCE SUMMARY'])
    writer.writerow(['Total Sellers', summary['total_sellers']])
    writer.writerow(['Active Sellers', summary['active_sellers']])
    writer.writerow(['Total Revenue Generated', money.text(summary['total_revenue_generated'])])
    writer.writerow([])
    
    # Write headers
    writer.writerow([
        'Rank', 'Name', 'Employee ID', 'Email', 'Total Sales', 'Total Revenue',
        'Average Sale', 'Items Sold', 'Commission Rate', 'Estimated Commission',
        'Performance Score', 'Last Sale'
    ])
    
    # Write data
    for seller in sellers_data:
        writer.writerow([
            seller['rank'],
            seller['name'],
            seller['employee_id'] or 'N/A',
            seller['email'],
            seller['total_sales'],
            money.text(seller['total_revenue']),
            money.text(seller['average_sale']),
            seller['total_items_sold'],
            f"{seller['commission_rate']:.2f}%",
            money.text(seller['estimated_commission']),
            f"{seller['performance_score']:,.2f}",
            seller['last_sale'] or 'Never'
        ])
    
    return response


def _export_inventory_report(products, format_type, report_data, money):
    """Export inventory data with financial metrics - CSV only"""
    if format_type.lower() != 'csv':
        return Response({'error': 'Only CSV export format is supported.'}, status=400)
    
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = f'attachment; filename="inventory_report_{timezone.now().strftime("%Y%m%d_%H%M")}.csv"'
    
    writer = csv.writer(response)
    
    # Write summary
    writer.writerow(['INVENTORY REPORT SUMMARY'])
    writer.writerow(['Total Products', report_data['summary']['total_products']])
    writer.writerow(['Stock Value', money.text(report_data['summary']['stock_value'])])
    writer.writerow(['Cost Value', money.text(report_data['summary']['cost_value'])])
    writer.writerow(['Potential Profit', money.text(report_data['summary']['potential_profit'])])
    writer.writerow(['Low Stock Products', report_data['summary']['low_stock_products']])
    writer.writerow(['Out of Stock Products', report_data['summary']['out_of_stock_products']])
    writer.writerow([])
    
    # Write detailed headers
    writer.writerow([
        'SKU', 'Name', 'Category', 'Stock', 'Min Stock', 'Unit Price', 'Cost Price',
        'Stock Value', 'Cost Value', 'Potential Profit', 'Profit Margin %', 'Stock Status'
    ])
    
    # Write product data
    for product in products.select_related('category'):
        stock_value = product.price * product.stock
        cost_value = product.cost_price * product.stock
        potential_profit = stock_value - cost_value
        stock_status = 'Out of Stock' if product.stock == 0 else ('Low Stock' if product.stock <= product.min_stock else 'In Stock')
        
        writer.writerow([
            product.sku,
            product.name,
            product.category.name if product.category else 'N/A',
            product.stock,
            product.min_stock,
            money.text(product.price),
            money.text(product.cost_price),
            money.text(stock_value),
            money.text(cost_value),
            money.text(potential_profit),
            f"{product.profit_margin:.2f}%",
            stock_status
        ])
    
    return response


@api_view(['GET'])
@permission_classes([permissions.IsAuthenticated, IsAdminUser])
def profit_and_loss(request):
    """Profit & loss for ?start_date=YYYY-MM-DD&end_date=YYYY-MM-DD (default: this month). ?export=xlsx downloads it."""
    vendor = current_vendor(request)
    from . import pnl
    start, end = pnl.period_from(request.query_params)
    report = pnl.build(vendor, start, end)
    if request.query_params.get('export') == 'xlsx':
        response = HttpResponse(
            pnl.to_xlsx(report, company=vendor.name, money=ShopMoney(vendor)),
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )
        response['Content-Disposition'] = f'attachment; filename="profit-and-loss_{start}_{end}.xlsx"'
        return response
    return Response(report)
