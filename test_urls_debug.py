#!/usr/bin/env python
"""
Test script to check Django URLs and endpoint availability
"""

import os
import django

# Setup Django
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'kitchenware.settings.development')
django.setup()

from django.urls import reverse, resolve
from django.test import Client
from django.contrib.auth import get_user_model
from apps.users.models import User

def test_urls():
    """Test URL resolution and endpoint availability"""
    print("🔍 Testing URL Configuration...")
    print("=" * 50)
    
    # Test URL patterns
    urls_to_test = [
        ('dashboard-stats', 'apps.reports.views.dashboard_stats'),
        ('sales-report', 'apps.reports.views.sales_report'),
        ('seller-performance', 'apps.reports.views.seller_performance'),
        ('inventory-report', 'apps.reports.views.inventory_report'),
        ('export-sales', 'apps.reports.views.export_sales_report'),
        ('export-products', 'apps.reports.views.export_products_report'),
        ('export-users', 'apps.reports.views.export_users_report'),
    ]
    
    print("📋 URL Resolution Tests:")
    for url_name, expected_view in urls_to_test:
        try:
            url = reverse(url_name)
            resolved = resolve(url)
            print(f"✅ {url_name:20} -> {url:30} -> {resolved.func.__module__}.{resolved.func.__name__}")
        except Exception as e:
            print(f"❌ {url_name:20} -> ERROR: {e}")
    
    print("\n🌐 Full URL Paths:")
    full_urls = [
        '/api/reports/dashboard/',
        '/api/reports/sales/',
        '/api/reports/sales/?format=csv',
        '/api/reports/sellers/',
        '/api/reports/sellers/?format=csv',
        '/api/reports/inventory/',
        '/api/reports/inventory/?format=csv',
        '/api/reports/exports/sales/',
        '/api/reports/exports/products/',
        '/api/reports/exports/users/',
    ]
    
    for url in full_urls:
        try:
            resolved = resolve(url)
            print(f"✅ {url:40} -> {resolved.func.__module__}.{resolved.func.__name__}")
        except Exception as e:
            print(f"❌ {url:40} -> ERROR: {e}")

def test_client_requests():
    """Test actual HTTP requests using Django test client"""
    print("\n🚀 Testing HTTP Requests...")
    print("=" * 50)
    
    client = Client()
    
    # Create admin user for testing
    try:
        admin_user = User.objects.filter(role='admin').first()
        if not admin_user:
            admin_user = User.objects.create_user(
                username='testadmin',
                email='admin@test.com',
                password='testpass123',
                role='admin',
                is_staff=True,
                is_superuser=True
            )
        
        # Login the client
        client.force_login(admin_user)
        print(f"🔐 Logged in as admin: {admin_user.username}")
        
    except Exception as e:
        print(f"❌ Failed to create/login admin user: {e}")
        return
    
    # Test endpoints
    endpoints = [
        ('Dashboard Stats', '/api/reports/dashboard/'),
        ('Sales Report', '/api/reports/sales/'),
        ('Sales CSV Export', '/api/reports/sales/?format=csv'),
        ('Seller Performance', '/api/reports/sellers/'),
        ('Seller CSV Export', '/api/reports/sellers/?format=csv'),
        ('Inventory Report', '/api/reports/inventory/'),
        ('Inventory CSV Export', '/api/reports/inventory/?format=csv'),
        ('Export Sales Direct', '/api/reports/exports/sales/'),
        ('Export Products Direct', '/api/reports/exports/products/'),
        ('Export Users Direct', '/api/reports/exports/users/'),
    ]
    
    for name, url in endpoints:
        try:
            response = client.get(url)
            status = response.status_code
            
            if status == 200:
                print(f"✅ {name:25} {url:40} -> {status}")
                # Check content type for CSV exports
                if 'format=csv' in url or '/exports/' in url:
                    content_type = response.get('Content-Type', '')
                    if 'text/csv' in content_type:
                        print(f"   📄 CSV Content-Type: {content_type}")
                    elif response.get('Content-Disposition'):
                        print(f"   📄 CSV Download: {response.get('Content-Disposition')}")
                
            elif status in [401, 403]:
                print(f"🔒 {name:25} {url:40} -> {status} (Authentication/Permission)")
            else:
                print(f"⚠️  {name:25} {url:40} -> {status}")
                
        except Exception as e:
            print(f"❌ {name:25} {url:40} -> ERROR: {e}")

def check_settings():
    """Check Django settings that might affect URL routing"""
    print("\n⚙️  Settings Check...")
    print("=" * 50)
    
    from django.conf import settings
    
    print(f"DEBUG: {settings.DEBUG}")
    print(f"ALLOWED_HOSTS: {settings.ALLOWED_HOSTS}")
    
    if hasattr(settings, 'ROOT_URLCONF'):
        print(f"ROOT_URLCONF: {settings.ROOT_URLCONF}")
    
    # Check if reports app is in INSTALLED_APPS
    if 'apps.reports' in settings.INSTALLED_APPS:
        print("✅ apps.reports is in INSTALLED_APPS")
    else:
        print("❌ apps.reports is NOT in INSTALLED_APPS")

if __name__ == '__main__':
    print("🧪 Django URL and Endpoint Test")
    print("=" * 50)
    
    check_settings()
    test_urls()
    test_client_requests()
    
    print("\n💡 Troubleshooting Tips:")
    print("- Make sure Django server is running: python manage.py runserver 127.0.0.1:8000")
    print("- Check that you're using 127.0.0.1:8000 not localhost:8000")
    print("- Verify admin authentication and permissions")
    print("- Check browser network tab for exact error details")
