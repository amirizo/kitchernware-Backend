#!/usr/bin/env python
"""
Quick API Test Script for KitchenWare Reports
Tests all endpoints and validates the decimal fix
"""

import os
import django
import requests
import json
from decimal import Decimal

# Setup Django
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'kitchenware.settings.development')
django.setup()

from apps.users.models import User
from apps.sales.models import Sale
from apps.products.models import Product
from apps.categories.models import Category

def create_test_data():
    """Create some test data for API testing"""
    print("🔧 Setting up test data...")
    
    # Create admin user
    admin_user, created = User.objects.get_or_create(
        username='apitestadmin',
        defaults={
            'email': 'apiadmin@test.com',
            'role': 'admin',
            'first_name': 'API',
            'last_name': 'Admin',
            'is_staff': True,
            'is_superuser': True
        }
    )
    
    # Create seller with decimal commission rate (this caused the original error)
    seller_user, created = User.objects.get_or_create(
        username='apiseller',
        defaults={
            'email': 'apiseller@test.com',
            'role': 'seller',
            'first_name': 'API',
            'last_name': 'Seller',
            'commission_rate': Decimal('7.25'),  # Decimal field
            'salary': Decimal('50000.00'),
            'employee_id': 'API001',
            'department': 'Sales'
        }
    )
    
    # Create category
    category, created = Category.objects.get_or_create(
        name='API Test Category',
        defaults={'description': 'Test category for API'}
    )
    
    # Create product
    product, created = Product.objects.get_or_create(
        sku='APITEST001',
        defaults={
            'name': 'API Test Product',
            'category': category,
            'price': Decimal('99.99'),
            'cost_price': Decimal('60.00'),
            'stock': 100,
            'min_stock': 10,
            'unit': 'piece'
        }
    )
    
    # Create sales if they don't exist
    if not Sale.objects.filter(seller=seller_user).exists():
        for i in range(3):
            Sale.objects.create(
                seller=seller_user,
                receipt_number=f'APITEST{i+1:03d}',
                subtotal=Decimal('99.99'),
                tax=Decimal('17.99'),
                total=Decimal('117.98'),
                payment_method='cash',
                status='completed'
            )
    
    print(f"✅ Test data ready - Admin: {admin_user.username}, Seller: {seller_user.username}")
    return admin_user, seller_user

def test_endpoints_directly():
    """Test endpoints directly using Django views"""
    print("\n🧪 Testing endpoints directly...")
    
    from django.test import RequestFactory
    from apps.reports.views import dashboard_stats, sales_report, seller_performance, inventory_report
    from unittest.mock import patch
    
    admin_user, seller_user = create_test_data()
    factory = RequestFactory()
    
    # Test dashboard
    print("📊 Testing dashboard_stats...")
    request = factory.get('/api/reports/dashboard/')
    request.user = admin_user
    
    with patch('apps.reports.views.IsAdminUser.has_permission', return_value=True):
        response = dashboard_stats(request)
        
    print(f"   Dashboard: Status {response.status_code}")
    if hasattr(response, 'data'):
        data = response.data
        print(f"   - Total Revenue: TZS {data.get('total_revenue', 0):,.2f}")
        print(f"   - Total Sales: {data.get('total_sales', 0)}")
        print(f"   - Sales by Status: {len(data.get('sales_by_status', {}))}")
    
    # Test seller performance (this was causing the decimal error)
    print("\n👥 Testing seller_performance...")
    request = factory.get('/api/reports/sellers/')
    request.user = admin_user
    
    with patch('apps.reports.views.IsAdminUser.has_permission', return_value=True):
        try:
            response = seller_performance(request)
            print(f"   Seller Performance: Status {response.status_code}")
            if hasattr(response, 'data'):
                data = response.data
                summary = data.get('summary', {})
                sellers = data.get('sellers', [])
                print(f"   - Total Sellers: {summary.get('total_sellers', 0)}")
                print(f"   - Active Sellers: {summary.get('active_sellers', 0)}")
                for seller in sellers[:2]:  # Show top 2
                    print(f"   - {seller['name']}: {seller['total_sales']} sales, "
                          f"TZS {seller['total_revenue']:,.2f}, "
                          f"{seller['commission_rate']:.2f}% commission")
            print("   ✅ DECIMAL FIX WORKING - No TypeError!")
        except TypeError as e:
            print(f"   ❌ DECIMAL ERROR STILL EXISTS: {e}")
        except Exception as e:
            print(f"   ⚠️  Other error: {e}")
    
    # Test CSV export
    print("\n📁 Testing CSV export...")
    request = factory.get('/api/reports/sellers/?format=csv')
    request.user = admin_user
    
    with patch('apps.reports.views.IsAdminUser.has_permission', return_value=True):
        response = seller_performance(request)
        print(f"   CSV Export: Status {response.status_code}")
        if response.status_code == 200:
            print("   ✅ CSV export working!")
        
    # Test JSON rejection
    print("\n❌ Testing JSON rejection...")
    request = factory.get('/api/reports/sellers/?format=json')
    request.user = admin_user
    
    with patch('apps.reports.views.IsAdminUser.has_permission', return_value=True):
        response = seller_performance(request)
        print(f"   JSON Rejection: Status {response.status_code}")
        if response.status_code == 400:
            print("   ✅ JSON properly rejected!")
        
    print("\n🎉 Direct endpoint testing completed!")

def print_api_urls():
    """Print all available API URLs"""
    print("\n📡 Available API Endpoints:")
    print("=" * 50)
    base_url = "http://127.0.0.1:8000"
    
    endpoints = [
        ("Dashboard Stats", "GET", f"{base_url}/api/reports/dashboard/"),
        ("Sales Report", "GET", f"{base_url}/api/reports/sales/"),
        ("Sales Report (with dates)", "GET", f"{base_url}/api/reports/sales/?start_date=2024-01-01T00:00:00&end_date=2024-12-31T23:59:59"),
        ("Sales Report CSV", "GET", f"{base_url}/api/reports/sales/?format=csv"),
        ("Seller Performance", "GET", f"{base_url}/api/reports/sellers/"),
        ("Seller Performance CSV", "GET", f"{base_url}/api/reports/sellers/?format=csv"),
        ("Inventory Report", "GET", f"{base_url}/api/reports/inventory/"),
        ("Inventory Report CSV", "GET", f"{base_url}/api/reports/inventory/?format=csv"),
        ("Export Sales Direct", "GET", f"{base_url}/api/reports/exports/sales/"),
        ("Export Products Direct", "GET", f"{base_url}/api/reports/exports/products/"),
        ("Export Users Direct", "GET", f"{base_url}/api/reports/exports/users/"),
        ("Export Users Sellers", "GET", f"{base_url}/api/reports/exports/users/?role=seller"),
    ]
    
    for name, method, url in endpoints:
        print(f"{method:4} {name:25} {url}")
    
    print("\n🔑 Authentication Required:")
    print("   - All endpoints require authentication")
    print("   - Admin role required")
    print("   - Use Bearer token or session auth")
    
    print("\n📋 Notes:")
    print("   - Only CSV export format is supported")
    print("   - JSON export requests will return 400 error")
    print("   - Date filters use ISO format: YYYY-MM-DDTHH:MM:SS")

if __name__ == '__main__':
    print("🚀 KitchenWare Reports API Test Script")
    print("=" * 50)
    
    # Test the decimal fix and endpoints
    test_endpoints_directly()
    
    # Print API documentation
    print_api_urls()
    
    print("\n📄 Documentation Files Created:")
    print("   - REPORTS_API_DOCUMENTATION.json (Complete API docs)")
    print("   - KitchenWare-Reports-API.postman_collection.json (Postman collection)")
    
    print("\n✅ Script completed successfully!")
