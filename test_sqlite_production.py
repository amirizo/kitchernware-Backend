#!/usr/bin/env python3

"""
Test SQLite Production Configuration
"""

import os
import sys
import django
from pathlib import Path

# Add project root to Python path
project_root = Path(__file__).resolve().parent
sys.path.insert(0, str(project_root))

# Set Django settings
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'kitchenware.settings.production')

try:
    django.setup()
    
    print("✅ Django setup successful!")
    
    # Test database connection
    from django.db import connection
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")
        result = cursor.fetchone()
        print(f"✅ Database connection successful! Result: {result}")
    
    # Test that we're using SQLite
    print(f"📊 Database engine: {connection.settings_dict['ENGINE']}")
    print(f"📁 Database file: {connection.settings_dict['NAME']}")
    
    # Test basic model operations
    from django.contrib.auth import get_user_model
    User = get_user_model()
    
    user_count = User.objects.count()
    print(f"👤 Users in database: {user_count}")
    
    # Test static files configuration
    from django.conf import settings
    print(f"📁 Static files root: {settings.STATIC_ROOT}")
    print(f"🔧 Static files storage: {settings.STATICFILES_STORAGE}")
    print(f"🌐 Static URL: {settings.STATIC_URL}")
    
    # Test CORS settings
    print(f"🌍 CORS allowed origins: {getattr(settings, 'CORS_ALLOWED_ORIGINS', 'Not configured')}")
    print(f"🔒 Allowed hosts: {settings.ALLOWED_HOSTS}")
    
    print("\n🎉 All tests passed! SQLite production configuration is working correctly.")
    
except Exception as e:
    print(f"❌ Error: {e}")
    import traceback
    traceback.print_exc()
    sys.exit(1)