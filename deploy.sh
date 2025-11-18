#!/bin/bash
# KitchenWare API Production Deployment Script

set -e  # Exit on any error

# Configuration
APP_NAME="kitchenware-api"
APP_DIR="/var/www/kitchenware"
REPO_URL="https://github.com/amirizo/kitchernware-Backend.git"
PYTHON_VERSION="3.11"
DOMAIN="api.mpendaemall.com"
FRONTEND_DOMAIN="kitchenware.mpendaemall.com"

echo "🚀 Starting KitchenWare API Deployment..."

# Check if running as root
if [ "$EUID" -ne 0 ]; then
    echo "❌ Please run this script as root (use sudo)"
    exit 1
fi

# Update system packages
echo "📦 Updating system packages..."
apt update && apt upgrade -y

# Install system dependencies
echo "🔧 Installing system dependencies..."
apt install -y \
    python3 \
    python3-pip \
    python3-venv \
    postgresql \
    postgresql-contrib \
    redis-server \
    nginx \
    supervisor \
    git \
    curl \
    certbot \
    python3-certbot-nginx

# Install Node.js (if needed for frontend build tools)
if ! command -v node &> /dev/null; then
    echo "📦 Installing Node.js..."
    curl -fsSL https://deb.nodesource.com/setup_18.x | bash -
    apt install -y nodejs
fi

# Create application user
echo "👤 Setting up application user..."
if ! id "www-data" &>/dev/null; then
    useradd --system --create-home --shell /bin/bash www-data
fi

# Create application directories
echo "📁 Creating application directories..."
mkdir -p $APP_DIR
mkdir -p /var/log/kitchenware
mkdir -p /var/run/kitchenware
chown -R www-data:www-data $APP_DIR /var/log/kitchenware /var/run/kitchenware

# Clone or update repository
echo "📥 Setting up application code..."
if [ -d "$APP_DIR/.git" ]; then
    echo "Updating existing repository..."
    cd $APP_DIR
    sudo -u www-data git pull origin main
else
    echo "Cloning repository..."
    sudo -u www-data git clone $REPO_URL $APP_DIR
    cd $APP_DIR
fi

# Set up Python virtual environment
echo "🐍 Setting up Python virtual environment..."
sudo -u www-data python3 -m venv venv
sudo -u www-data $APP_DIR/venv/bin/pip install --upgrade pip

# Install Python dependencies
echo "📦 Installing Python dependencies..."
sudo -u www-data $APP_DIR/venv/bin/pip install -r requirements.txt

# Set up environment file
echo "⚙️  Setting up environment configuration..."
if [ ! -f "$APP_DIR/.env" ]; then
    echo "Creating .env file from template..."
    cp $APP_DIR/.env.production.example $APP_DIR/.env
    echo "⚠️  Please edit $APP_DIR/.env with your production settings!"
    echo "⚠️  Don't forget to set SECRET_KEY, database settings, and other configurations."
fi

# Set up PostgreSQL database
echo "🗄️  Setting up PostgreSQL database..."
sudo -u postgres createdb kitchenware_production || echo "Database may already exist"
sudo -u postgres createuser kitchenware_user || echo "User may already exist"
sudo -u postgres psql -c "ALTER USER kitchenware_user WITH PASSWORD 'change_this_password';"
sudo -u postgres psql -c "GRANT ALL PRIVILEGES ON DATABASE kitchenware_production TO kitchenware_user;"

# Run database migrations
echo "🔄 Running database migrations..."
cd $APP_DIR
sudo -u www-data $APP_DIR/venv/bin/python manage.py makemigrations
sudo -u www-data $APP_DIR/venv/bin/python manage.py migrate

# Collect static files
echo "📦 Collecting static files..."
sudo -u www-data $APP_DIR/venv/bin/python manage.py collectstatic --noinput

# Create superuser (prompt for this)
echo "👑 Creating Django superuser..."
echo "Please create a superuser account:"
sudo -u www-data $APP_DIR/venv/bin/python manage.py createsuperuser

# Set up systemd service
echo "🔧 Setting up systemd service..."
cp $APP_DIR/kitchenware-api.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable kitchenware-api
systemctl start kitchenware-api

# Set up Nginx
echo "🌐 Setting up Nginx..."
cp $APP_DIR/nginx.conf.example /etc/nginx/sites-available/kitchenware
ln -sf /etc/nginx/sites-available/kitchenware /etc/nginx/sites-enabled/
rm -f /etc/nginx/sites-enabled/default

# Test Nginx configuration
nginx -t

# Get SSL certificates with Certbot
echo "🔒 Setting up SSL certificates..."
certbot --nginx -d $DOMAIN -d $FRONTEND_DOMAIN --non-interactive --agree-tos --email admin@mpendaemall.com

# Start services
echo "🔄 Starting services..."
systemctl restart nginx
systemctl restart kitchenware-api

# Set up automatic SSL renewal
echo "🔄 Setting up automatic SSL renewal..."
systemctl enable certbot.timer

# Set up log rotation
echo "📝 Setting up log rotation..."
cat > /etc/logrotate.d/kitchenware << EOF
/var/log/kitchenware/*.log {
    daily
    missingok
    rotate 52
    compress
    delaycompress
    notifempty
    create 644 www-data www-data
    postrotate
        systemctl reload kitchenware-api
    endscript
}
EOF

# Set proper permissions
echo "🔐 Setting proper permissions..."
chown -R www-data:www-data $APP_DIR
chmod -R 755 $APP_DIR
chmod 600 $APP_DIR/.env

echo "✅ Deployment completed successfully!"
echo ""
echo "🌐 Your KitchenWare API should now be available at:"
echo "   https://$DOMAIN"
echo ""
echo "📊 Admin panel available at:"
echo "   https://$DOMAIN/admin/"
echo ""
echo "📚 API documentation available at:"
echo "   https://$DOMAIN/api/docs/"
echo ""
echo "🔍 Check service status with:"
echo "   systemctl status kitchenware-api"
echo "   systemctl status nginx"
echo ""
echo "📝 Check logs with:"
echo "   journalctl -u kitchenware-api -f"
echo "   tail -f /var/log/nginx/kitchenware_*.log"
echo ""
echo "⚠️  Important:"
echo "   1. Edit $APP_DIR/.env with your production settings"
echo "   2. Update database password in PostgreSQL and .env file"
echo "   3. Configure email settings for notifications"
echo "   4. Test all functionality before going live"

# Final status check
echo "🔍 Final status check..."
systemctl is-active --quiet kitchenware-api && echo "✅ KitchenWare API service is running" || echo "❌ KitchenWare API service is not running"
systemctl is-active --quiet nginx && echo "✅ Nginx is running" || echo "❌ Nginx is not running"

echo "🎉 Deployment script completed!"