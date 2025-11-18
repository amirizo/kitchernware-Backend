#!/bin/bash

# Fix Production Issues Script
echo "🔧 Fixing KitchenWare API Production Issues..."

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# Function to print colored output
print_status() {
    echo -e "${GREEN}[INFO]${NC} $1"
}

print_warning() {
    echo -e "${YELLOW}[WARNING]${NC} $1"
}

print_error() {
    echo -e "${RED}[ERROR]${NC} $1"
}

# Check if running as root or with sudo access
if [[ $EUID -eq 0 ]]; then
    print_warning "Running as root. Some commands may need to be adjusted."
fi

# Step 1: Fix PostgreSQL Database Connection
print_status "Step 1: Checking PostgreSQL service..."
sudo systemctl status postgresql || print_error "PostgreSQL is not running!"

print_status "Step 2: Setting up database user and permissions..."
echo "Please run the following commands to fix the database connection:"
echo ""
echo "# Switch to postgres user and create/fix the database"
echo "sudo -u postgres psql"
echo "CREATE DATABASE kitchenware;"
echo "CREATE USER kitchenware_user WITH PASSWORD 'your_secure_password';"
echo "GRANT ALL PRIVILEGES ON DATABASE kitchenware TO kitchenware_user;"
echo "ALTER USER kitchenware_user CREATEDB;"
echo "\\q"
echo ""
print_warning "Remember to update your .env file with the correct database credentials!"

# Step 3: Fix Static Files
print_status "Step 3: Collecting static files..."
cd /var/www/api

# Activate virtual environment
if [ -d "venv" ]; then
    source venv/bin/activate
    print_status "Virtual environment activated"
else
    print_error "Virtual environment not found!"
    exit 1
fi

# Create static directory if it doesn't exist
mkdir -p static
mkdir -p staticfiles

# Collect static files
print_status "Collecting static files..."
python manage.py collectstatic --noinput --clear

# Step 4: Run migrations
print_status "Step 4: Running database migrations..."
python manage.py migrate

# Step 5: Reload systemd and restart services
print_status "Step 5: Reloading systemd and restarting services..."
sudo systemctl daemon-reload

# Restart Gunicorn
print_status "Restarting Gunicorn service..."
sudo systemctl restart gunicorn-api

# Restart Nginx
print_status "Restarting Nginx service..."
sudo systemctl restart nginx

# Step 6: Check service status
print_status "Step 6: Checking service status..."
echo ""
echo "=== Gunicorn Status ==="
sudo systemctl status gunicorn-api --no-pager -l
echo ""
echo "=== Nginx Status ==="
sudo systemctl status nginx --no-pager -l

# Step 7: Show recent logs
print_status "Step 7: Showing recent application logs..."
echo ""
echo "=== Recent Gunicorn Logs (last 20 lines) ==="
sudo journalctl -u gunicorn-api --no-pager -n 20

print_status "Production issues fix script completed!"
print_warning "If database connection issues persist, check the .env file and PostgreSQL configuration."
print_warning "If static file issues persist, try running 'python manage.py collectstatic --clear --noinput' manually."