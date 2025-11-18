#!/usr/bin/env python
import os
import django
from decimal import Decimal

# Setup Django
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'kitchenware.settings.development')
django.setup()

from django.test import TestCase, RequestFactory
from django.contrib.auth.models import AnonymousUser
from apps.users.models import User
from apps.sales.models import Sale
from apps.reports.views import seller_performance

def test_decimal_fix():
    """Test that the decimal/float type mismatch is fixed"""
    print("🧪 Testing seller performance decimal fix...")
    
    # Create test users
    admin_user, created = User.objects.get_or_create(
        username='testadmin',
        defaults={
            'email': 'admin@test.com',
            'role': 'admin',
            'first_name': 'Test',
            'last_name': 'Admin'
        }
    )
    
    seller_user, created = User.objects.get_or_create(
        username='testseller',
        defaults={
            'email': 'seller@test.com',
            'role': 'seller',
            'first_name': 'Test',
            'last_name': 'Seller',
            'commission_rate': Decimal('5.50')  # This is the problematic Decimal field
        }
    )
    
    print(f"✅ Created test users - Admin: {admin_user.username}, Seller: {seller_user.username}")
    print(f"   Seller commission rate: {seller_user.commission_rate} (type: {type(seller_user.commission_rate)})")
    
    # Create test sale to ensure revenue calculation works
    if not Sale.objects.filter(seller=seller_user).exists():
        sale = Sale.objects.create(
            seller=seller_user,
            receipt_number='TEST001',
            subtotal=Decimal('100.00'),
            tax=Decimal('18.00'),
            total=Decimal('118.00'),
            payment_method='cash',
            status='completed'
        )
        print(f"✅ Created test sale: {sale.receipt_number} for TZS {sale.total}")
    
    # Test the calculation that was causing the error
    try:
        print("\n🧮 Testing commission calculation...")
        total_revenue = 118.0  # float from aggregation
        commission_rate = seller_user.commission_rate  # Decimal
        
        # This should NOT cause TypeError anymore
        commission = float(total_revenue * float(commission_rate) / 100)
        print(f"✅ Commission calculation successful: {commission}")
        
        # Test the full seller performance function
        print("\n🚀 Testing full seller performance function...")
        factory = RequestFactory()
        request = factory.get('/api/reports/sellers/')
        request.user = admin_user
        
        # Mock the permission checking
        from unittest.mock import patch
        with patch('apps.reports.views.IsAdminUser.has_permission', return_value=True):
            response = seller_performance(request)
            
        print(f"✅ Seller performance function executed successfully!")
        print(f"   Response status: {response.status_code}")
        
        if hasattr(response, 'data') and response.data:
            summary = response.data.get('summary', {})
            sellers = response.data.get('sellers', [])
            print(f"   Summary: {len(sellers)} sellers, {summary.get('active_sellers', 0)} active")
            
            if sellers:
                for seller in sellers:
                    print(f"   - {seller['name']}: {seller['total_sales']} sales, "
                          f"TZS {seller['total_revenue']:,.2f} revenue, "
                          f"{seller['commission_rate']:.2f}% commission, "
                          f"TZS {seller['estimated_commission']:,.2f} estimated commission")
    
    except Exception as e:
        print(f"❌ ERROR: {str(e)}")
        import traceback
        traceback.print_exc()
        return False
    
    print("\n🎉 SUCCESS: All tests passed! Decimal/float issue is fixed.")
    return True

if __name__ == '__main__':
    test_decimal_fix()
