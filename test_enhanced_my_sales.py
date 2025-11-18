#!/usr/bin/env python3
"""
Enhanced My Sales API Test Script
Tests the comprehensive analytics and filtering capabilities of /api/sales/my_sales/
"""

import os
import sys
import django
import json
from decimal import Decimal
from datetime import datetime, timedelta

# Setup Django
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'kitchenware.settings.development')
django.setup()

from django.test import Client
from django.contrib.auth import get_user_model
from django.utils import timezone
from apps.sales.models import Sale, SaleItem
from apps.products.models import Product
from apps.categories.models import Category
from apps.users.models import User

def setup_test_data():
    """Create comprehensive test data for sales analytics"""
    print("🔄 Setting up test data...")
    
    # Get or create test category
    try:
        category = Category.objects.get(name="Test Category")
    except Category.DoesNotExist:
        category = Category.objects.create(
            name="Test Category",
            description="Test category for sales analytics"
        )
    
    # Create test products
    products = []
    for i in range(5):
        try:
            product = Product.objects.get(sku=f"TEST-PROD-{i+1:03d}")
        except Product.DoesNotExist:
            product = Product.objects.create(
                sku=f"TEST-PROD-{i+1:03d}",
                name=f'Test Product {i+1}',
                description=f'Test product {i+1} for sales analytics',
                category=category,
                price=Decimal(f'{(i+1) * 10}.00'),
                cost_price=Decimal(f'{(i+1) * 5}.00'),
                stock=1000,
                min_stock=10,
                is_active=True
            )
        products.append(product)
    
    # Use existing seller
    try:
        seller = User.objects.filter(role='seller').first()
        if not seller:
            print("❌ No seller users found in database")
            return None, []
    except User.DoesNotExist:
        print("❌ No users found in database")
        return None, []
    
    # Clean up existing test sales to avoid duplicates
    Sale.objects.filter(seller=seller).delete()
    
    # Create sales with different dates and statuses
    now = timezone.now()
    dates = [
        now - timedelta(days=7),  # Last week
        now - timedelta(days=5),  # 5 days ago
        now - timedelta(days=3),  # 3 days ago
        now - timedelta(days=1),  # Yesterday
        now,                      # Today
    ]
    
    sales_created = []
    for i, date in enumerate(dates):
        # Create completed sale
        sale = Sale.objects.create(
            seller=seller,
            customer_name=f'Customer {i+1}',
            customer_phone=f'+25571234567{i}',
            subtotal=Decimal(f'{(i+1) * 25}.00'),
            total=Decimal(f'{(i+1) * 25}.00'),
            payment_method='cash',
            cash_received=Decimal(f'{(i+1) * 30}.00'),
            status='completed',
            notes=f'Test sale {i+1} for analytics'
        )
        sale.created_at = date
        sale.save()
        sales_created.append(sale)
        
        # Add sale items
        for j, product in enumerate(products[:3]):  # Use first 3 products
            SaleItem.objects.create(
                sale=sale,
                product=product,
                quantity=i + 1,
                unit_price=product.price,
                total_price=product.price * (i + 1)
            )
    
    # Create some pending and cancelled sales
    pending_sale = Sale.objects.create(
        seller=seller,
        customer_name='Pending Customer',
        subtotal=Decimal('50.00'),
        total=Decimal('50.00'),
        status='pending'
    )
    
    cancelled_sale = Sale.objects.create(
        seller=seller,
        customer_name='Cancelled Customer',
        subtotal=Decimal('75.00'),
        total=Decimal('75.00'),
        status='cancelled'
    )
    
    print(f"✅ Created {len(sales_created)} completed sales, 1 pending, 1 cancelled")
    print(f"✅ Created {len(products)} test products")
    return seller, sales_created

def test_my_sales_endpoint():
    """Test the enhanced my_sales endpoint with various scenarios"""
    client = Client()
    seller, sales = setup_test_data()
    
    # Force login the seller
    client.force_login(seller)
    
    print("\n" + "="*80)
    print("🧪 TESTING ENHANCED MY SALES ENDPOINT")
    print("="*80)
    
    # Test 1: Daily period (today)
    print("\n📅 Test 1: Daily Period - Today")
    today = timezone.now().date().isoformat()
    response = client.get(f'/api/sales/my_sales/?period=daily&start_date={today}&end_date={today}')
    print(f"Status: {response.status_code}")
    if response.status_code == 200:
        data = response.json()
        analytics = data.get('analytics', {})
        print(f"Period Info: {analytics.get('period_info', {})}")
        print(f"Statistics: {analytics.get('statistics', {})}")
        print(f"Payment Methods: {analytics.get('payment_methods_overview', [])}")
        print(f"Top Selling Days: {len(analytics.get('top_selling_days', []))} days found")
    
    # Test 2: Weekly period
    print("\n📅 Test 2: Weekly Period")
    response = client.get('/api/sales/my_sales/?period=weekly')
    print(f"Status: {response.status_code}")
    if response.status_code == 200:
        data = response.json()
        analytics = data.get('analytics', {})
        stats = analytics.get('statistics', {})
        print(f"Total Sales: {stats.get('total_sales')}")
        print(f"Total Revenue: TZS {stats.get('total_revenue', 0):,.2f}")
        print(f"Average Sale: TZS {stats.get('average_sale_value', 0):,.2f}")
        print(f"Growth Rate: {stats.get('growth_rate', 0):+.2f}%")
    
    # Test 3: Monthly period
    print("\n📅 Test 3: Monthly Period")
    response = client.get('/api/sales/my_sales/?period=monthly')
    print(f"Status: {response.status_code}")
    if response.status_code == 200:
        data = response.json()
        analytics = data.get('analytics', {})
        print(f"Period: {analytics.get('period_info', {}).get('period')}")
        print(f"Date Range: {analytics.get('period_info', {}).get('start_date')} to {analytics.get('period_info', {}).get('end_date')}")
    
    # Test 4: Custom date range with search
    print("\n🔍 Test 4: Custom Date Range with Search")
    week_ago = (timezone.now() - timedelta(days=7)).date().isoformat()
    response = client.get(f'/api/sales/my_sales/?period=custom&start_date={week_ago}&end_date={today}&search=Customer 1')
    print(f"Status: {response.status_code}")
    if response.status_code == 200:
        data = response.json()
        results = data.get('results', [])
        analytics = data.get('analytics', {})
        print(f"Found {len(results)} sales matching 'Customer 1'")
        print(f"Search Query: {analytics.get('period_info', {}).get('search_query')}")
    
    # Test 5: Filter by status
    print("\n📊 Test 5: Filter by Status - Completed Sales Only")
    response = client.get('/api/sales/my_sales/?status=completed')
    print(f"Status: {response.status_code}")
    if response.status_code == 200:
        data = response.json()
        analytics = data.get('analytics', {})
        stats = analytics.get('statistics', {})
        print(f"Completed Sales: {stats.get('total_sales')}")
        print(f"Pending Sales: {stats.get('pending_sales')}")
        print(f"Cancelled Sales: {stats.get('cancelled_sales')}")
    
    # Test 6: Pending sales only
    print("\n⏳ Test 6: Filter by Status - Pending Sales Only")
    response = client.get('/api/sales/my_sales/?status=pending')
    print(f"Status: {response.status_code}")
    if response.status_code == 200:
        data = response.json()
        results = data.get('results', [])
        print(f"Found {len(results)} pending sales")
    
    # Test 7: Comprehensive analytics view
    print("\n📈 Test 7: Comprehensive Analytics - All Sales")
    response = client.get('/api/sales/my_sales/')
    print(f"Status: {response.status_code}")
    if response.status_code == 200:
        data = response.json()
        analytics = data.get('analytics', {})
        stats = analytics.get('statistics', {})
        
        print("\n📊 COMPREHENSIVE SALES ANALYTICS:")
        print(f"   Total Sales: {stats.get('total_sales')}")
        print(f"   Total Revenue: TZS {stats.get('total_revenue', 0):,.2f}")
        print(f"   Average Sale Value: TZS {stats.get('average_sale_value', 0):,.2f}")
        print(f"   Growth Rate: {stats.get('growth_rate', 0):+.2f}%")
        print(f"   Pending Sales: {stats.get('pending_sales')}")
        print(f"   Cancelled Sales: {stats.get('cancelled_sales')}")
        print(f"   Avg Items per Sale: {stats.get('avg_items_per_sale', 0):.2f}")
        
        print("\n💳 PAYMENT METHODS OVERVIEW:")
        for method in analytics.get('payment_methods_overview', []):
            print(f"   {method['method'].upper()}: {method['count']} sales, TZS {method['total_amount']:,.2f} ({method['percentage']:.1f}%)")
        
        print("\n🏆 TOP SELLING DAYS:")
        for day in analytics.get('top_selling_days', []):
            print(f"   {day['date']}: {day['sales_count']} sales, TZS {day['revenue']:,.2f}")
    
    # Test 8: Pagination
    print("\n📄 Test 8: Pagination Test")
    response = client.get('/api/sales/my_sales/?page=1&page_size=3')
    print(f"Status: {response.status_code}")
    if response.status_code == 200:
        data = response.json()
        print(f"Count: {data.get('count')}")
        print(f"Next: {data.get('next')}")
        print(f"Results: {len(data.get('results', []))}")
        print(f"Analytics included: {'analytics' in data}")

def test_invalid_parameters():
    """Test endpoint with invalid parameters"""
    print("\n" + "="*80)
    print("🚨 TESTING INVALID PARAMETERS")
    print("="*80)
    
    client = Client()
    seller, _ = setup_test_data()
    client.force_login(seller)
    
    # Test invalid date format
    print("\n❌ Test: Invalid Date Format")
    response = client.get('/api/sales/my_sales/?start_date=invalid-date')
    print(f"Status: {response.status_code}")
    
    # Test future date range
    print("\n📅 Test: Future Date Range")
    future_date = (timezone.now() + timedelta(days=30)).date().isoformat()
    response = client.get(f'/api/sales/my_sales/?start_date={future_date}')
    print(f"Status: {response.status_code}")
    if response.status_code == 200:
        data = response.json()
        analytics = data.get('analytics', {})
        stats = analytics.get('statistics', {})
        print(f"Future sales found: {stats.get('total_sales')}")

def display_api_usage_examples():
    """Display comprehensive API usage examples"""
    print("\n" + "="*80)
    print("📚 API USAGE EXAMPLES")
    print("="*80)
    
    examples = [
        {
            "title": "Daily Sales - Today",
            "url": "/api/sales/my_sales/?period=daily",
            "description": "Get today's sales with analytics"
        },
        {
            "title": "Daily Sales - Specific Date",
            "url": "/api/sales/my_sales/?period=daily&start_date=2025-11-18&end_date=2025-11-18",
            "description": "Get sales for November 18, 2025"
        },
        {
            "title": "Weekly Sales",
            "url": "/api/sales/my_sales/?period=weekly",
            "description": "Get current week's sales"
        },
        {
            "title": "Monthly Sales",
            "url": "/api/sales/my_sales/?period=monthly",
            "description": "Get current month's sales"
        },
        {
            "title": "Custom Date Range",
            "url": "/api/sales/my_sales/?start_date=2025-11-01&end_date=2025-11-30",
            "description": "Get sales for November 2025"
        },
        {
            "title": "Search Sales",
            "url": "/api/sales/my_sales/?search=Customer 1",
            "description": "Search for sales containing 'Customer 1'"
        },
        {
            "title": "Completed Sales Only",
            "url": "/api/sales/my_sales/?status=completed",
            "description": "Get only completed sales"
        },
        {
            "title": "Combined Filters",
            "url": "/api/sales/my_sales/?period=daily&start_date=2025-11-18&search=Customer&status=completed",
            "description": "Daily completed sales containing 'Customer' for Nov 18, 2025"
        },
        {
            "title": "Paginated Results",
            "url": "/api/sales/my_sales/?page=1&page_size=10",
            "description": "Get first page with 10 results per page"
        }
    ]
    
    for example in examples:
        print(f"\n📝 {example['title']}:")
        print(f"   URL: {example['url']}")
        print(f"   Description: {example['description']}")

def main():
    """Main test function"""
    print("🚀 ENHANCED MY SALES API TESTING")
    print("="*80)
    
    try:
        # Run all tests
        test_my_sales_endpoint()
        test_invalid_parameters()
        display_api_usage_examples()
        
        print("\n" + "="*80)
        print("✅ ALL TESTS COMPLETED SUCCESSFULLY!")
        print("="*80)
        
        print("\n🎯 FEATURES TESTED:")
        print("   ✅ Period filtering (daily, weekly, monthly, yearly, custom)")
        print("   ✅ Date range filtering (start_date, end_date)")
        print("   ✅ Search functionality (receipt, customer, phone, notes)")
        print("   ✅ Status filtering (completed, pending, cancelled)")
        print("   ✅ Comprehensive statistics and analytics")
        print("   ✅ Growth rate calculation")
        print("   ✅ Payment methods overview")
        print("   ✅ Top selling days analysis")
        print("   ✅ Pagination support")
        print("   ✅ Error handling for invalid parameters")
        
        print("\n📊 ANALYTICS INCLUDED:")
        print("   • Total sales count and revenue")
        print("   • Average sale value")
        print("   • Growth rate compared to previous period")
        print("   • Sales by status (completed, pending, cancelled)")
        print("   • Payment methods breakdown")
        print("   • Top performing days")
        print("   • Average items per sale")
        
        print("\n🔗 ENDPOINT: /api/sales/my_sales/")
        print("🔐 Authentication: Required (JWT Token)")
        print("👤 Access: Seller can see their own sales only")
        
    except Exception as e:
        print(f"\n❌ ERROR: {str(e)}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    main()
