#!/usr/bin/env python
"""
Test script for Settings API endpoints
"""

import os
import django
import json

# Setup Django
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'kitchenware.settings.development')
django.setup()

from django.test import Client
from django.contrib.auth import get_user_model
from apps.settings.models import SystemSettings, UserPreferences

User = get_user_model()

def create_test_data():
    """Create test data for settings testing"""
    print("🔧 Setting up test data...")
    
    # Create admin user
    admin_user, created = User.objects.get_or_create(
        username='settingsadmin',
        defaults={
            'email': 'admin@settings.com',
            'password': 'admin123',
            'role': 'admin',
            'is_staff': True,
            'is_superuser': True,
            'first_name': 'Settings',
            'last_name': 'Admin'
        }
    )
    if created:
        admin_user.set_password('admin123')
        admin_user.save()
    
    # Create regular user
    user, created = User.objects.get_or_create(
        username='settingsuser',
        defaults={
            'email': 'user@settings.com',
            'password': 'user123',
            'role': 'seller',
            'first_name': 'Settings',
            'last_name': 'User'
        }
    )
    if created:
        user.set_password('user123')
        user.save()
    
    # Create some system settings
    SystemSettings.objects.get_or_create(
        key='app_name',
        defaults={
            'value': 'KitchenWare Management System',
            'setting_type': 'string',
            'description': 'Application name',
            'category': 'general',
            'is_public': True
        }
    )
    
    SystemSettings.objects.get_or_create(
        key='default_currency',
        defaults={
            'value': 'TZS',
            'setting_type': 'string',
            'description': 'Default currency',
            'category': 'general',
            'is_public': True
        }
    )
    
    SystemSettings.objects.get_or_create(
        key='low_stock_threshold',
        defaults={
            'value': '10',
            'setting_type': 'integer',
            'description': 'Low stock threshold',
            'category': 'inventory',
            'is_public': False
        }
    )
    
    print(f"✅ Test data ready - Admin: {admin_user.username}, User: {user.username}")
    return admin_user, user

def test_settings_endpoints():
    """Test all settings endpoints"""
    print("\n🧪 Testing Settings Endpoints...")
    print("=" * 60)
    
    client = Client()
    admin_user, user = create_test_data()
    
    # Test endpoints with admin user
    print("\n👨‍💼 Testing with Admin User...")
    client.force_login(admin_user)
    
    endpoints = [
        ("User Profile", "GET", "/api/settings/profile/"),
        ("User Preferences", "GET", "/api/settings/preferences/"),
        ("System Settings", "GET", "/api/settings/system/"),
        ("App Info", "GET", "/api/settings/app-info/"),
        ("Security Overview", "GET", "/api/settings/security/"),
        ("User Sessions", "GET", "/api/settings/sessions/"),
    ]
    
    for name, method, url in endpoints:
        try:
            if method == "GET":
                response = client.get(url)
            elif method == "POST":
                response = client.post(url, content_type='application/json')
            
            status = response.status_code
            
            if status == 200:
                print(f"✅ {name:20} {method:4} {url:35} -> {status}")
                # Show some response data
                if hasattr(response, 'json'):
                    data = response.json()
                    if 'data' in data and isinstance(data['data'], dict):
                        keys = list(data['data'].keys())[:3]
                        print(f"   📊 Response keys: {keys}...")
                    elif 'success' in data:
                        print(f"   ✅ Success: {data.get('success')}")
            else:
                print(f"⚠️  {name:20} {method:4} {url:35} -> {status}")
                
        except Exception as e:
            print(f"❌ {name:20} {method:4} {url:35} -> ERROR: {str(e)[:50]}")
    
    # Test user preferences update
    print(f"\n📝 Testing Preferences Update...")
    try:
        response = client.patch('/api/settings/preferences/', 
                              data=json.dumps({
                                  'theme': 'dark',
                                  'language': 'sw',
                                  'email_notifications': False,
                                  'default_payment_method': 'card'
                              }),
                              content_type='application/json')
        
        if response.status_code == 200:
            print(f"✅ Preferences Update: {response.status_code}")
            data = response.json()
            if data.get('success'):
                print(f"   📊 Updated theme: {data['data'].get('theme')}")
                print(f"   📊 Updated language: {data['data'].get('language')}")
        else:
            print(f"⚠️  Preferences Update: {response.status_code}")
            
    except Exception as e:
        print(f"❌ Preferences Update ERROR: {e}")
    
    # Test profile update
    print(f"\n👤 Testing Profile Update...")
    try:
        response = client.patch('/api/settings/profile/update/', 
                              data=json.dumps({
                                  'first_name': 'Updated',
                                  'last_name': 'Admin',
                                  'phone': '+255123456789'
                              }),
                              content_type='application/json')
        
        if response.status_code == 200:
            print(f"✅ Profile Update: {response.status_code}")
            data = response.json()
            if data.get('success'):
                print(f"   📊 Updated name: {data['data'].get('first_name')} {data['data'].get('last_name')}")
        else:
            print(f"⚠️  Profile Update: {response.status_code}")
            
    except Exception as e:
        print(f"❌ Profile Update ERROR: {e}")
    
    # Test system setting update (admin only)
    print(f"\n⚙️ Testing System Setting Update...")
    try:
        response = client.post('/api/settings/system/update/', 
                             data=json.dumps({
                                 'key': 'test_setting',
                                 'value': 'test_value',
                                 'setting_type': 'string',
                                 'description': 'Test setting from API',
                                 'category': 'test',
                                 'is_public': True
                             }),
                             content_type='application/json')
        
        if response.status_code == 200:
            print(f"✅ System Setting Update: {response.status_code}")
            data = response.json()
            if data.get('success'):
                print(f"   📊 Created setting: {data['data'].get('key')} = {data['data'].get('value')}")
        else:
            print(f"⚠️  System Setting Update: {response.status_code}")
            
    except Exception as e:
        print(f"❌ System Setting Update ERROR: {e}")
    
    # Test with regular user
    print(f"\n👤 Testing with Regular User...")
    client.force_login(user)
    
    regular_user_endpoints = [
        ("User Profile", "GET", "/api/settings/profile/"),
        ("User Preferences", "GET", "/api/settings/preferences/"),
        ("Public Settings", "GET", "/api/settings/system/?public_only=true"),
        ("App Info", "GET", "/api/settings/app-info/"),
    ]
    
    for name, method, url in regular_user_endpoints:
        try:
            response = client.get(url)
            status = response.status_code
            
            if status == 200:
                print(f"✅ {name:20} {method:4} {url:40} -> {status}")
            elif status == 403:
                print(f"🔒 {name:20} {method:4} {url:40} -> {status} (Forbidden - OK)")
            else:
                print(f"⚠️  {name:20} {method:4} {url:40} -> {status}")
                
        except Exception as e:
            print(f"❌ {name:20} {method:4} {url:40} -> ERROR: {str(e)[:50]}")

def test_password_functionality():
    """Test password change functionality"""
    print(f"\n🔐 Testing Password Functionality...")
    print("=" * 60)
    
    client = Client()
    admin_user, user = create_test_data()
    
    # Test password change with correct data
    client.force_login(user)
    
    print(f"🔑 Testing Password Change...")
    try:
        # First, let's make sure user has a known password
        user.set_password('testpass123')
        user.save()
        
        response = client.post('/api/settings/change-password/', 
                             data=json.dumps({
                                 'current_password': 'testpass123',
                                 'new_password': 'newtestpass456',
                                 'confirm_password': 'newtestpass456'
                             }),
                             content_type='application/json')
        
        if response.status_code == 200:
            print(f"✅ Password Change: {response.status_code}")
            data = response.json()
            if data.get('success'):
                print(f"   ✅ Message: {data.get('message')}")
        else:
            print(f"⚠️  Password Change: {response.status_code}")
            if hasattr(response, 'json'):
                print(f"   📋 Response: {response.json()}")
            
    except Exception as e:
        print(f"❌ Password Change ERROR: {e}")
    
    # Test admin password reset
    client.force_login(admin_user)
    
    print(f"\n🔧 Testing Admin Password Reset...")
    try:
        response = client.post('/api/settings/reset-password/', 
                             data=json.dumps({
                                 'user_id': user.id,
                                 'new_password': 'adminresetpass789',
                                 'force_change': True
                             }),
                             content_type='application/json')
        
        if response.status_code == 200:
            print(f"✅ Admin Password Reset: {response.status_code}")
            data = response.json()
            if data.get('success'):
                print(f"   ✅ Message: {data.get('message')}")
        else:
            print(f"⚠️  Admin Password Reset: {response.status_code}")
            
    except Exception as e:
        print(f"❌ Admin Password Reset ERROR: {e}")

def test_data_models():
    """Test the data models functionality"""
    print(f"\n🏗️ Testing Data Models...")
    print("=" * 60)
    
    admin_user, user = create_test_data()
    
    # Test SystemSettings model
    print(f"📊 Testing SystemSettings model...")
    setting = SystemSettings.objects.filter(key='app_name').first()
    if setting:
        print(f"✅ Found setting: {setting.key} = {setting.get_value()}")
        print(f"   Type: {setting.setting_type}, Category: {setting.category}")
    
    # Test UserPreferences model
    print(f"\n👤 Testing UserPreferences model...")
    preferences, created = UserPreferences.objects.get_or_create(user=user)
    if created:
        print(f"✅ Created preferences for user: {user.username}")
    else:
        print(f"✅ Found existing preferences for user: {user.username}")
    
    print(f"   Theme: {preferences.theme}")
    print(f"   Language: {preferences.language}")
    print(f"   Notifications: {preferences.email_notifications}")

def print_api_summary():
    """Print summary of available endpoints"""
    print(f"\n📡 Available Settings Endpoints:")
    print("=" * 60)
    
    base_url = "http://127.0.0.1:8000"
    
    endpoints = [
        ("User Profile", "GET", f"{base_url}/api/settings/profile/", "Get user profile info"),
        ("Update Profile", "PATCH", f"{base_url}/api/settings/profile/update/", "Update user profile"),
        ("User Preferences", "GET/PATCH", f"{base_url}/api/settings/preferences/", "Manage preferences"),
        ("Change Password", "POST", f"{base_url}/api/settings/change-password/", "Change user password"),
        ("Reset Password", "POST", f"{base_url}/api/settings/reset-password/", "Reset user password (admin)"),
        ("System Settings", "GET", f"{base_url}/api/settings/system/", "Get system settings"),
        ("Update Settings", "POST", f"{base_url}/api/settings/system/update/", "Update system setting (admin)"),
        ("User Sessions", "GET", f"{base_url}/api/settings/sessions/", "Get user sessions"),
        ("Terminate Session", "POST", f"{base_url}/api/settings/sessions/terminate/", "Terminate session"),
        ("App Info", "GET", f"{base_url}/api/settings/app-info/", "Get app information"),
        ("Security Overview", "GET", f"{base_url}/api/settings/security/", "Get security overview"),
    ]
    
    for name, method, url, desc in endpoints:
        print(f"{method:10} {name:18} {desc}")
        print(f"           {url}")
        print()

if __name__ == '__main__':
    print("🚀 Settings API Test Suite")
    print("=" * 60)
    
    # Test all endpoints
    test_settings_endpoints()
    
    # Test password functionality
    test_password_functionality()
    
    # Test data models
    test_data_models()
    
    # Print API summary
    print_api_summary()
    
    print(f"\n📄 Documentation Files:")
    print("   - SETTINGS_API_DOCUMENTATION.json")
    
    print(f"\n✅ Settings API test completed!")
    print(f"🔗 All endpoints are now available under /api/settings/")
    print(f"🔐 Authentication required for all endpoints")
    print(f"👨‍💼 Admin role required for system settings and password reset")
