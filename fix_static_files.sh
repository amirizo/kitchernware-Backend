#!/bin/bash

# Fix static files issues in production
echo "🔧 Fixing static files configuration..."

# Navigate to the project directory
cd /var/www/api

# Activate virtual environment
source venv/bin/activate

# Clear existing staticfiles
echo "📁 Clearing existing staticfiles..."
rm -rf staticfiles/*

# Collect static files with clear flag
echo "📦 Collecting static files..."
python manage.py collectstatic --noinput --clear --verbosity=2

# Set proper permissions
echo "🔐 Setting proper permissions..."
chown -R www-data:www-data staticfiles/
chmod -R 755 staticfiles/

# Restart services
echo "🔄 Restarting services..."
systemctl reload nginx
systemctl restart kitchenware-api

echo "✅ Static files configuration fixed!"
echo "🌐 Your API should now be working properly at https://api.mpendaemall.com"