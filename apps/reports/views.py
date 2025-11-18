from rest_framework import permissions, status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response
from django.http import HttpResponse
from django.db.models import Sum, Count, F, Avg
from django.utils import timezone
from datetime import datetime, timedelta
import csv
import json
from apps.sales.models import Sale, SaleItem
from apps.products.models import Product
from apps.users.models import User
from apps.core.permissions import IsAdminUser


@api_view(['GET'])
@permission_classes([permissions.IsAuthenticated, IsAdminUser])
def dashboard_stats(request):
    """Get enhanced dashboard statistics"""
    all_sales = Sale.objects.all()
    completed_sales = all_sales.filter(status='completed')
    products = Product.objects.all()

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
        'total_sellers': User.objects.filter(role='seller').count(),
        'sales_by_status': sales_by_status,
        'inventory_summary': {
            'total_stock_value': float(sum(p.price * p.stock for p in products)),
            'total_cost_value': float(sum(p.cost_price * p.stock for p in products)),
            'potential_profit': float(sum((p.price - p.cost_price) * p.stock for p in products)),
        }
    }
    return Response(stats)


@api_view(['GET'])
@permission_classes([permissions.IsAuthenticated, IsAdminUser])
def sales_report(request):
    """Get detailed sales report with summary"""
    start_date = request.query_params.get('start_date')
    end_date = request.query_params.get('end_date')
    export_format = request.query_params.get('format')

    sales = Sale.objects.filter(status='completed')

    if start_date:
        from datetime import datetime
        try:
            sales = sales.filter(created_at__gte=datetime.fromisoformat(start_date))
        except ValueError:
            return Response({'error': 'Invalid start_date format. Use ISO format.'}, status=400)
    
    if end_date:
        from datetime import datetime
        try:
            sales = sales.filter(created_at__lte=datetime.fromisoformat(end_date))
        except ValueError:
            return Response({'error': 'Invalid end_date format. Use ISO format.'}, status=400)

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
            'cash': {
                'count': sales.filter(payment_method='cash').count(),
                'amount': float(sales.filter(payment_method='cash').aggregate(total=Sum('total'))['total'] or 0)
            }
        }
    }

    # Sales by status breakdown
    status_breakdown = {}
    all_sales = Sale.objects.all()
    if start_date:
        all_sales = all_sales.filter(created_at__gte=datetime.fromisoformat(start_date))
    if end_date:
        all_sales = all_sales.filter(created_at__lte=datetime.fromisoformat(end_date))
    
    for status, status_label in Sale.STATUS_CHOICES:
        status_sales = all_sales.filter(status=status)
        status_breakdown[status] = {
            'count': status_sales.count(),
            'revenue': float(status_sales.aggregate(total=Sum('total'))['total'] or 0)
        }

    # Top performing products
    from django.db.models import Count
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
        'date_range': {
            'start_date': start_date,
            'end_date': end_date
        }
    }

    # Handle export
    if export_format:
        return _export_sales_data(sales, export_format, report)
    
    return Response(report)


@api_view(['GET'])
@permission_classes([permissions.IsAuthenticated, IsAdminUser])
def seller_performance(request):
    """Get enhanced seller performance report with ranking"""
    export_format = request.query_params.get('format')
    
    sellers = User.objects.filter(role='seller')
    sellers_data = []

    for seller in sellers:
        sales = Sale.objects.filter(seller=seller, status='completed')
        total_revenue = float(sales.aggregate(total=Sum('total'))['total'] or 0)
        total_sales = sales.count()
        avg_sale = float(sales.aggregate(avg=Avg('total'))['avg'] or 0)
        
        # Individual performance metrics
        total_items_sold = sum([item.quantity for sale in sales for item in sale.items.all()])
        total_commission = 0
        if seller.commission_rate and total_revenue:
            total_commission = float(total_revenue * seller.commission_rate / 100)
        
        # Performance scores (simple scoring system)
        performance_score = (total_revenue * 0.4) + (total_sales * 0.3) + (avg_sale * 0.3)
        
        sellers_data.append({
            'id': seller.id,
            'name': seller.get_full_name(),
            'email': seller.email,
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

    # Handle export
    if export_format:
        return _export_seller_performance(sellers_data, export_format, performance_summary)
    
    return Response(result)


@api_view(['GET'])
@permission_classes([permissions.IsAuthenticated, IsAdminUser])
def inventory_report(request):
    """Get enhanced inventory report with financial metrics"""
    export_format = request.query_params.get('format')
    
    products = Product.objects.all()
    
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
        } for p in products.order_by('-stock')[:10]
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
    
    # Handle export
    if export_format:
        return _export_inventory_report(products, export_format, report)
    
    return Response(report)


@api_view(['GET'])
@permission_classes([permissions.IsAuthenticated, IsAdminUser])
def export_sales_report(request):
    """Export sales report as CSV"""
    format_type = request.query_params.get('format', 'csv').lower()
    start_date = request.query_params.get('start_date')
    end_date = request.query_params.get('end_date')
    
    # Build queryset
    sales = Sale.objects.filter(status='completed').select_related('seller').prefetch_related('items__product')
    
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
    
    if format_type == 'csv':
        return _export_sales_csv(sales)
    elif format_type == 'json':
        return _export_sales_json(sales)
    else:
        return Response({'error': 'Unsupported format. Use csv or json.'}, status=400)


def _export_sales_csv(sales):
    """Export sales as CSV"""
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = f'attachment; filename="sales_report_{timezone.now().strftime("%Y%m%d_%H%M")}.csv"'
    
    writer = csv.writer(response)
    
    # Write header
    writer.writerow([
        'Receipt Number', 'Date', 'Seller', 'Customer', 'Customer Phone',
        'Subtotal', 'Tax', 'Discount', 'Total', 'Payment Method', 'Status',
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
            str(sale.subtotal),
            str(sale.tax),
            str(sale.discount),
            str(sale.total),
            sale.payment_method,
            sale.status,
            sale.items.count(),
            sale.notes or ''
        ])
    
    return response


def _export_sales_json(sales):
    """Export sales as JSON"""
    data = []
    for sale in sales:
        sale_data = {
            'receipt_number': sale.receipt_number,
            'date': sale.created_at.isoformat(),
            'seller': {
                'id': sale.seller.id,
                'name': sale.seller.get_full_name(),
                'email': sale.seller.email
            },
            'customer': {
                'name': sale.customer_name,
                'phone': sale.customer_phone
            },
            'subtotal': float(sale.subtotal),
            'tax': float(sale.tax),
            'discount': float(sale.discount),
            'total': float(sale.total),
            'payment_method': sale.payment_method,
            'status': sale.status,
            'notes': sale.notes,
            'items': [
                {
                    'product_name': item.product.name,
                    'product_sku': item.product.sku,
                    'quantity': item.quantity,
                    'unit_price': float(item.unit_price),
                    'total_price': float(item.total_price),
                    'discount': float(item.discount)
                }
                for item in sale.items.all()
            ]
        }
        data.append(sale_data)
    
    response = HttpResponse(json.dumps(data, indent=2), content_type='application/json')
    response['Content-Disposition'] = f'attachment; filename="sales_report_{timezone.now().strftime("%Y%m%d_%H%M")}.json"'
    return response


@api_view(['GET'])
@permission_classes([permissions.IsAuthenticated, IsAdminUser])
def export_products_report(request):
    """Export products/inventory report as CSV"""
    format_type = request.query_params.get('format', 'csv').lower()
    
    products = Product.objects.select_related('category').all()
    
    if format_type == 'csv':
        return _export_products_csv(products)
    elif format_type == 'json':
        return _export_products_json(products)
    else:
        return Response({'error': 'Unsupported format. Use csv or json.'}, status=400)


def _export_products_csv(products):
    """Export products as CSV"""
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = f'attachment; filename="products_report_{timezone.now().strftime("%Y%m%d_%H%M")}.csv"'
    
    writer = csv.writer(response)
    
    # Write header
    writer.writerow([
        'SKU', 'Name', 'Category', 'Price', 'Cost Price', 'Stock', 'Min Stock',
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
            str(product.price),
            str(product.cost_price),
            product.stock,
            product.min_stock,
            product.unit,
            product.brand or 'N/A',
            product.supplier or 'N/A',
            product.material or 'N/A',
            str(product.weight) if product.weight else 'N/A',
            f"{product.profit_margin:.2f}%" if hasattr(product, 'profit_margin') else 'N/A',
            stock_status,
            str(inventory_value),
            product.created_at.strftime('%Y-%m-%d')
        ])
    
    return response


def _export_products_json(products):
    """Export products as JSON"""
    data = []
    for product in products:
        stock_status = 'out_of_stock' if product.stock == 0 else ('low_stock' if product.stock <= product.min_stock else 'in_stock')
        
        product_data = {
            'sku': product.sku,
            'name': product.name,
            'description': product.description,
            'category': {
                'id': product.category.id if product.category else None,
                'name': product.category.name if product.category else None
            },
            'price': float(product.price),
            'cost_price': float(product.cost_price),
            'stock': product.stock,
            'min_stock': product.min_stock,
            'unit': product.unit,
            'brand': product.brand,
            'supplier': product.supplier,
            'material': product.material,
            'weight': float(product.weight) if product.weight else None,
            'profit_margin': product.profit_margin if hasattr(product, 'profit_margin') else None,
            'stock_status': stock_status,
            'inventory_value': float(product.price * product.stock),
            'created_at': product.created_at.isoformat(),
            'is_active': product.is_active
        }
        data.append(product_data)
    
    response = HttpResponse(json.dumps(data, indent=2), content_type='application/json')
    response['Content-Disposition'] = f'attachment; filename="products_report_{timezone.now().strftime("%Y%m%d_%H%M")}.json"'
    return response


@api_view(['GET'])
@permission_classes([permissions.IsAuthenticated, IsAdminUser])
def export_users_report(request):
    """Export users report as CSV"""
    format_type = request.query_params.get('format', 'csv').lower()
    role_filter = request.query_params.get('role')
    
    users = User.objects.all()
    if role_filter:
        users = users.filter(role=role_filter)
    
    if format_type == 'csv':
        return _export_users_csv(users)
    elif format_type == 'json':
        return _export_users_json(users)
    else:
        return Response({'error': 'Unsupported format. Use csv or json.'}, status=400)


def _export_users_csv(users):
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
            str(user.salary) if user.salary else 'N/A',
            str(user.commission_rate) if user.commission_rate else 'N/A',
            'Yes' if user.is_active else 'No',
            user.date_joined.strftime('%Y-%m-%d'),
            user.last_login.strftime('%Y-%m-%d %H:%M:%S') if user.last_login else 'Never'
        ])
    
    return response


def _export_users_json(users):
    """Export users as JSON"""
    data = []
    for user in users:
        # Calculate sales data for sellers
        sales_data = None
        if user.role == 'seller':
            sales = Sale.objects.filter(seller=user, status='completed')
            sales_data = {
                'total_sales': sales.count(),
                'total_revenue': float(sales.aggregate(total=Sum('total'))['total'] or 0),
                'average_sale': float(sales.aggregate(avg=Avg('total'))['avg'] or 0)
            }
        
        user_data = {
            'id': user.id,
            'username': user.username,
            'email': user.email,
            'first_name': user.first_name,
            'last_name': user.last_name,
            'full_name': user.get_full_name(),
            'role': user.role,
            'phone': user.phone,
            'address': user.address,
            'employee_id': user.employee_id,
            'department': user.department,
            'salary': float(user.salary) if user.salary else None,
            'commission_rate': float(user.commission_rate) if user.commission_rate else None,
            'is_active': user.is_active,
            'date_joined': user.date_joined.isoformat(),
            'last_login': user.last_login.isoformat() if user.last_login else None,
            'sales_performance': sales_data
        }
        data.append(user_data)
    
    response = HttpResponse(json.dumps(data, indent=2), content_type='application/json')
    response['Content-Disposition'] = f'attachment; filename="users_report_{timezone.now().strftime("%Y%m%d_%H%M")}.json"'
    return response


def _export_sales_data(sales, format_type, report_data):
    """Export sales data with summary"""
    if format_type.lower() == 'csv':
        response = HttpResponse(content_type='text/csv')
        response['Content-Disposition'] = f'attachment; filename="sales_report_{timezone.now().strftime("%Y%m%d_%H%M")}.csv"'
        
        writer = csv.writer(response)
        
        # Write summary header
        writer.writerow(['SALES REPORT SUMMARY'])
        writer.writerow(['Total Sales', report_data['summary']['total_sales']])
        writer.writerow(['Total Revenue', f"TZS {report_data['summary']['total_revenue']:,.2f}"])
        writer.writerow(['Average Sale', f"TZS {report_data['summary']['average_sale']:,.2f}"])
        writer.writerow(['Total Items Sold', report_data['summary']['total_items_sold']])
        writer.writerow([])  # Empty row
        
        # Write detailed data header
        writer.writerow(['DETAILED SALES DATA'])
        writer.writerow([
            'Receipt Number', 'Date', 'Seller', 'Customer', 'Customer Phone',
            'Subtotal', 'Tax', 'Discount', 'Total', 'Payment Method', 'Status', 'Items Count'
        ])
        
        # Write sales data
        for sale in sales.select_related('seller').prefetch_related('items'):
            writer.writerow([
                sale.receipt_number,
                sale.created_at.strftime('%Y-%m-%d %H:%M:%S'),
                sale.seller.get_full_name(),
                sale.customer_name or 'N/A',
                sale.customer_phone or 'N/A',
                str(sale.subtotal),
                str(sale.tax),
                str(sale.discount),
                str(sale.total),
                sale.payment_method,
                sale.status,
                sale.items.count()
            ])
        
        return response
    
    elif format_type.lower() == 'json':
        data = {
            'summary': report_data['summary'],
            'sales': []
        }
        
        for sale in sales.select_related('seller').prefetch_related('items__product'):
            data['sales'].append({
                'receipt_number': sale.receipt_number,
                'date': sale.created_at.isoformat(),
                'seller': sale.seller.get_full_name(),
                'customer': sale.customer_name,
                'subtotal': float(sale.subtotal),
                'tax': float(sale.tax),
                'discount': float(sale.discount),
                'total': float(sale.total),
                'payment_method': sale.payment_method,
                'status': sale.status,
                'items': [
                    {
                        'product': item.product.name,
                        'quantity': item.quantity,
                        'unit_price': float(item.unit_price),
                        'total_price': float(item.total_price)
                    } for item in sale.items.all()
                ]
            })
        
        response = HttpResponse(json.dumps(data, indent=2), content_type='application/json')
        response['Content-Disposition'] = f'attachment; filename="sales_report_{timezone.now().strftime("%Y%m%d_%H%M")}.json"'
        return response
    
    else:
        return Response({'error': 'Unsupported format. Use csv or json.'}, status=400)


def _export_seller_performance(sellers_data, format_type, summary):
    """Export seller performance data"""
    if format_type.lower() == 'csv':
        response = HttpResponse(content_type='text/csv')
        response['Content-Disposition'] = f'attachment; filename="seller_performance_{timezone.now().strftime("%Y%m%d_%H%M")}.csv"'
        
        writer = csv.writer(response)
        
        # Write summary
        writer.writerow(['SELLER PERFORMANCE SUMMARY'])
        writer.writerow(['Total Sellers', summary['total_sellers']])
        writer.writerow(['Active Sellers', summary['active_sellers']])
        writer.writerow(['Total Revenue Generated', f"TZS {summary['total_revenue_generated']:,.2f}"])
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
                f"TZS {seller['total_revenue']:,.2f}",
                f"TZS {seller['average_sale']:,.2f}",
                seller['total_items_sold'],
                f"{seller['commission_rate']:.2f}%",
                f"TZS {seller['estimated_commission']:,.2f}",
                f"{seller['performance_score']:,.2f}",
                seller['last_sale'] or 'Never'
            ])
        
        return response
    
    elif format_type.lower() == 'json':
        data = {
            'summary': summary,
            'sellers': sellers_data
        }
        
        response = HttpResponse(json.dumps(data, indent=2), content_type='application/json')
        response['Content-Disposition'] = f'attachment; filename="seller_performance_{timezone.now().strftime("%Y%m%d_%H%M")}.json"'
        return response
    
    else:
        return Response({'error': 'Unsupported format. Use csv or json.'}, status=400)


def _export_inventory_report(products, format_type, report_data):
    """Export inventory data with financial metrics"""
    if format_type.lower() == 'csv':
        response = HttpResponse(content_type='text/csv')
        response['Content-Disposition'] = f'attachment; filename="inventory_report_{timezone.now().strftime("%Y%m%d_%H%M")}.csv"'
        
        writer = csv.writer(response)
        
        # Write summary
        writer.writerow(['INVENTORY REPORT SUMMARY'])
        writer.writerow(['Total Products', report_data['summary']['total_products']])
        writer.writerow(['Stock Value', f"TZS {report_data['summary']['stock_value']:,.2f}"])
        writer.writerow(['Cost Value', f"TZS {report_data['summary']['cost_value']:,.2f}"])
        writer.writerow(['Potential Profit', f"TZS {report_data['summary']['potential_profit']:,.2f}"])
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
                f"TZS {product.price:,.2f}",
                f"TZS {product.cost_price:,.2f}",
                f"TZS {stock_value:,.2f}",
                f"TZS {cost_value:,.2f}",
                f"TZS {potential_profit:,.2f}",
                f"{product.profit_margin:.2f}%",
                stock_status
            ])
        
        return response
    
    elif format_type.lower() == 'json':
        data = {
            'summary': report_data['summary'],
            'category_breakdown': report_data['category_breakdown'],
            'products': []
        }
        
        for product in products.select_related('category'):
            data['products'].append({
                'sku': product.sku,
                'name': product.name,
                'category': product.category.name if product.category else None,
                'stock': product.stock,
                'min_stock': product.min_stock,
                'unit_price': float(product.price),
                'cost_price': float(product.cost_price),
                'stock_value': float(product.price * product.stock),
                'cost_value': float(product.cost_price * product.stock),
                'potential_profit': float((product.price - product.cost_price) * product.stock),
                'profit_margin': product.profit_margin,
                'stock_status': 'out_of_stock' if product.stock == 0 else ('low_stock' if product.stock <= product.min_stock else 'in_stock')
            })
        
        response = HttpResponse(json.dumps(data, indent=2), content_type='application/json')
        response['Content-Disposition'] = f'attachment; filename="inventory_report_{timezone.now().strftime("%Y%m%d_%H%M")}.json"'
        return response
    
    else:
        return Response({'error': 'Unsupported format. Use csv or json.'}, status=400)
