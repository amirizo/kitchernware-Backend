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
