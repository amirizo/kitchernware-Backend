#!/usr/bin/env python3
"""
Production Readiness Test Script for KitchenWare API
Run this script to verify your production configuration is correct.
"""

import os
import sys
import django
from pathlib import Path

# Add the project directory to the Python path
project_root = Path(__file__).parent
sys.path.insert(0, str(project_root))

# Set Django settings for production testing
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'kitchenware.settings.production')

try:
    django.setup()
except Exception as e:
    print(f"❌ Django setup failed: {e}")
    sys.exit(1)

def test_imports():
    """Test if all required modules can be imported"""
    print("🧪 Testing imports...")
    
    try:
        import rest_framework
        print("✅ Django REST Framework")
    except ImportError:
        print("❌ Django REST Framework not found")
        return False
        
    try:
        import corsheaders
        print("✅ CORS Headers")
    except ImportError:
        print("❌ CORS Headers not found")
        return False
        
    try:
        import whitenoise
        print("✅ WhiteNoise")
    except ImportError:
        print("❌ WhiteNoise not found")
        return False
        
    try:
        import psycopg
        print("✅ PostgreSQL adapter (psycopg)")
    except ImportError:
        print("❌ PostgreSQL adapter not found")
        return False
        
    try:
        import redis
        print("✅ Redis")
    except ImportError:
        print("❌ Redis not found")
        return False
        
    try:
        import gunicorn
        print("✅ Gunicorn")
    except ImportError:
        print("❌ Gunicorn not found")
        return False
    
    return True

def test_settings():
    """Test production settings"""
    print("\n⚙️ Testing settings...")
    
    from django.conf import settings
    
    # Check DEBUG is False
    if not settings.DEBUG:
        print("✅ DEBUG = False")
    else:
        print("❌ DEBUG should be False in production")
        return False
    
    # Check ALLOWED_HOSTS
    if settings.ALLOWED_HOSTS:
        print(f"✅ ALLOWED_HOSTS configured: {settings.ALLOWED_HOSTS}")
    else:
        print("❌ ALLOWED_HOSTS not configured")
        return False
    
    # Check SECRET_KEY
    if settings.SECRET_KEY and len(settings.SECRET_KEY) > 20:
        print("✅ SECRET_KEY configured")
    else:
        print("❌ SECRET_KEY not properly configured")
        return False
    
    # Check database configuration
    if settings.DATABASES['default']['ENGINE'] == 'django.db.backends.postgresql':
        print("✅ PostgreSQL database configured")
    else:
        print("❌ PostgreSQL not configured")
        return False
    
    # Check CORS settings
    if hasattr(settings, 'CORS_ALLOWED_ORIGINS') and settings.CORS_ALLOWED_ORIGINS:
        print(f"✅ CORS configured: {settings.CORS_ALLOWED_ORIGINS}")
    else:
        print("❌ CORS not properly configured")
        return False
    
    # Check static files
    if hasattr(settings, 'STATICFILES_STORAGE') and 'whitenoise' in settings.STATICFILES_STORAGE.lower():
        print("✅ WhiteNoise static file storage configured")
    else:
        print("❌ WhiteNoise not properly configured")
        return False
    
    return True

def test_apps():
    """Test if all apps are properly configured"""
    print("\n📱 Testing apps...")
    
    from django.apps import apps
    
    required_apps = [
        'apps.users',
        'apps.authentication', 
        'apps.products',
        'apps.categories',
        'apps.sales',
        'apps.inventory',
        'apps.reports',
        'apps.settings',
        'apps.notifications',
    ]
    
    for app_name in required_apps:
        try:
            app = apps.get_app_config(app_name.split('.')[-1])
            print(f"✅ {app_name}")
        except Exception as e:
            print(f"❌ {app_name}: {e}")
            return False
    
    return True

def test_urls():
    """Test URL configuration"""
    print("\n🌐 Testing URL configuration...")
    
    try:
        from django.urls import reverse
        
        # Test some key URLs
        test_urls = [
            ('admin:index', 'Admin panel'),
            ('api-docs', 'API Documentation'),
        ]
        
        for url_name, description in test_urls:
            try:
                url = reverse(url_name)
                print(f"✅ {description}: {url}")
            except Exception as e:
                print(f"❌ {description}: {e}")
                
    except Exception as e:
        print(f"❌ URL configuration error: {e}")
        return False
    
    return True

def test_static_files():
    """Test static files configuration"""
    print("\n📦 Testing static files...")
    
    from django.conf import settings
    from django.core.management import execute_from_command_line
    import tempfile
    
    try:
        # Check static URL
        if settings.STATIC_URL:
            print(f"✅ STATIC_URL: {settings.STATIC_URL}")
        else:
            print("❌ STATIC_URL not configured")
            return False
            
        # Check static root
        if settings.STATIC_ROOT:
            print(f"✅ STATIC_ROOT: {settings.STATIC_ROOT}")
        else:
            print("❌ STATIC_ROOT not configured")
            return False
            
        # Check media configuration
        if settings.MEDIA_URL and settings.MEDIA_ROOT:
            print(f"✅ MEDIA_URL: {settings.MEDIA_URL}")
            print(f"✅ MEDIA_ROOT: {settings.MEDIA_ROOT}")
        else:
            print("❌ Media files not properly configured")
            return False
            
    except Exception as e:
        print(f"❌ Static files configuration error: {e}")
        return False
    
    return True

def test_security_settings():
    """Test security settings for production"""
    print("\n🔒 Testing security settings...")
    
    from django.conf import settings
    
    security_checks = [
        ('SECURE_SSL_REDIRECT', True),
        ('SECURE_BROWSER_XSS_FILTER', True),
        ('SECURE_CONTENT_TYPE_NOSNIFF', True),
        ('SESSION_COOKIE_SECURE', True),
        ('CSRF_COOKIE_SECURE', True),
        ('SECURE_HSTS_SECONDS', lambda x: x > 0),
    ]
    
    all_passed = True
    
    for setting_name, expected in security_checks:
        if hasattr(settings, setting_name):
            value = getattr(settings, setting_name)
            if callable(expected):
                passed = expected(value)
            else:
                passed = value == expected
                
            if passed:
                print(f"✅ {setting_name}: {value}")
            else:
                print(f"❌ {setting_name}: {value} (should be {expected})")
                all_passed = False
        else:
            print(f"❌ {setting_name}: Not configured")
            all_passed = False
    
    return all_passed

def main():
    """Run all production readiness tests"""
    print("🚀 KitchenWare API Production Readiness Test")
    print("=" * 60)
    
    tests = [
        ("Imports", test_imports),
        ("Settings", test_settings),
        ("Apps", test_apps),
        ("URLs", test_urls),
        ("Static Files", test_static_files),
        ("Security", test_security_settings),
    ]
    
    passed = 0
    total = len(tests)
    
    for test_name, test_func in tests:
        print(f"\n🔍 Running {test_name} test...")
        try:
            if test_func():
                passed += 1
                print(f"✅ {test_name} test PASSED")
            else:
                print(f"❌ {test_name} test FAILED")
        except Exception as e:
            print(f"❌ {test_name} test ERROR: {e}")
    
    print("\n" + "=" * 60)
    print(f"📊 TEST RESULTS: {passed}/{total} tests passed")
    
    if passed == total:
        print("🎉 All tests passed! Your application is production ready.")
        print("\n📋 Next steps:")
        print("1. Set up your .env file with production values")
        print("2. Configure PostgreSQL database")
        print("3. Set up Redis server")
        print("4. Configure domain DNS records")
        print("5. Run the deployment script")
        print("6. Set up SSL certificates")
        return 0
    else:
        print(f"❌ {total - passed} tests failed. Please fix the issues before deploying.")
        return 1

if __name__ == "__main__":
    sys.exit(main())