#!/bin/bash

# Fix production deployment issues for KitchenWare API with SQLite
# Run this script on the production server

set -e  # Exit on any error

echo "🔧 Fixing production deployment issues with SQLite..."

# Navigate to project directory
cd /var/www/api || { echo "❌ Project directory not found"; exit 1; }

echo "📋 Step 1: Reload systemd daemon"
sudo systemctl daemon-reload

echo "🛑 Step 2: Stop services"
sudo systemctl stop gunicorn-api nginx 2>/dev/null || echo "Services weren't running"

echo "📦 Step 3: Activate virtual environment and install dependencies"
source venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt

echo "🗂️ Step 4: Create necessary directories"
mkdir -p staticfiles
mkdir -p media
mkdir -p /var/log/kitchenware
sudo chown -R $USER:$USER /var/log/kitchenware

echo "📁 Step 5: Set proper permissions for SQLite database"
# Ensure database directory and file have proper permissions
touch db.sqlite3
chmod 664 db.sqlite3
sudo chown www-data:www-data db.sqlite3
sudo chown www-data:www-data .  # Directory needs write permissions for SQLite

echo "🗃️ Step 6: Run database migrations"
python manage.py migrate --settings=kitchenware.settings.production

echo "🎨 Step 7: Collect static files"
# Clear existing static files
rm -rf staticfiles/*
python manage.py collectstatic --noinput --settings=kitchenware.settings.production

echo "👤 Step 8: Create superuser (if needed)"
echo "Creating superuser..."
python manage.py shell --settings=kitchenware.settings.production << EOF
from django.contrib.auth import get_user_model
User = get_user_model()
if not User.objects.filter(username='admin').exists():
    User.objects.create_superuser('admin', 'admin@mpendaemall.com', 'admin123')
    print('Superuser created: admin/admin123')
else:
    print('Superuser already exists')
EOF

echo "🔧 Step 9: Set proper file permissions"
sudo chown -R www-data:www-data staticfiles/
sudo chown -R www-data:www-data media/
sudo chmod -R 755 staticfiles/
sudo chmod -R 755 media/

echo "🚀 Step 10: Start services"
sudo systemctl start gunicorn-api
sudo systemctl start nginx

echo "✅ Step 11: Enable services to start on boot"
sudo systemctl enable gunicorn-api
sudo systemctl enable nginx

echo "🔍 Step 12: Check service status"
echo "Gunicorn status:"
sudo systemctl status gunicorn-api --no-pager -l

echo "Nginx status:"
sudo systemctl status nginx --no-pager -l

echo "✅ Production deployment fixed with SQLite!"
echo "🌐 Your API should now be accessible at: https://api.mpendaemall.com"
echo ""
echo "📝 Admin access:"
echo "   URL: https://api.mpendaemall.com/admin/"
echo "   Username: admin"
echo "   Password: admin123"
echo ""
echo "🔍 To check logs:"
echo "   sudo journalctl -u gunicorn-api -f"
echo "   sudo journalctl -u nginx -f"