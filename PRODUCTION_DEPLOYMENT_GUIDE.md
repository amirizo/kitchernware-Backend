# 🚀 KitchenWare API Production Deployment Guide

This guide will help you deploy the KitchenWare API to production with proper configuration for `https://api.mpendaemall.com` and `https://kitchenware.mpendaemall.com`.

## ✅ Production Features Configured

### 🔧 **Django Settings**
- ✅ **DEBUG = False** for production
- ✅ **WhiteNoise** for static file serving
- ✅ **CORS** configured for `*.mpendaemall.com`
- ✅ **Allowed Hosts** configured for your domains
- ✅ **Security settings** (HTTPS, HSTS, CSP)
- ✅ **PostgreSQL** database configuration
- ✅ **Redis** for caching and sessions

### 🌐 **Infrastructure**
- ✅ **Nginx** reverse proxy configuration
- ✅ **Gunicorn** WSGI server
- ✅ **SSL/TLS** with Let's Encrypt
- ✅ **Systemd** service management
- ✅ **Log rotation** and monitoring

## 🚀 Quick Deployment (Automated)

### Option 1: One-Command Deployment
```bash
# On your production server (Ubuntu/Debian)
curl -fsSL https://raw.githubusercontent.com/amirizo/kitchernware-Backend/main/deploy.sh | sudo bash
```

### Option 2: Manual Deployment
```bash
# Download the deployment script
wget https://raw.githubusercontent.com/amirizo/kitchernware-Backend/main/deploy.sh

# Make it executable
chmod +x deploy.sh

# Run deployment
sudo ./deploy.sh
```

## 🔧 Manual Deployment Steps

### 1. **Server Preparation**
```bash
# Update system
sudo apt update && sudo apt upgrade -y

# Install dependencies
sudo apt install -y python3 python3-pip python3-venv postgresql redis-server nginx git curl
```

### 2. **Application Setup**
```bash
# Create application directory
sudo mkdir -p /var/www/kitchenware
cd /var/www/kitchenware

# Clone repository
sudo git clone https://github.com/amirizo/kitchernware-Backend.git .

# Create virtual environment
sudo python3 -m venv venv
sudo venv/bin/pip install -r requirements.txt
```

### 3. **Environment Configuration**
```bash
# Copy environment template
sudo cp .env.production.example .env

# Edit environment file
sudo nano .env
```

**Required .env settings:**
```bash
SECRET_KEY=your-super-secret-key-here
DEBUG=False
DJANGO_SETTINGS_MODULE=kitchenware.settings.production

ALLOWED_HOSTS=api.mpendaemall.com,kitchenware.mpendaemall.com
CORS_ALLOWED_ORIGINS=https://kitchenware.mpendaemall.com,https://api.mpendaemall.com

DB_NAME=kitchenware_production
DB_USER=kitchenware_user
DB_PASSWORD=secure_database_password
DB_HOST=localhost
DB_PORT=5432

REDIS_URL=redis://localhost:6379/0

EMAIL_HOST_USER=your-email@gmail.com
EMAIL_HOST_PASSWORD=your-app-password
```

### 4. **Database Setup**
```bash
# Create PostgreSQL database and user
sudo -u postgres createdb kitchenware_production
sudo -u postgres createuser kitchenware_user
sudo -u postgres psql -c "ALTER USER kitchenware_user WITH PASSWORD 'secure_database_password';"
sudo -u postgres psql -c "GRANT ALL PRIVILEGES ON DATABASE kitchenware_production TO kitchenware_user;"

# Run migrations
sudo venv/bin/python manage.py migrate

# Collect static files
sudo venv/bin/python manage.py collectstatic --noinput

# Create superuser
sudo venv/bin/python manage.py createsuperuser
```

### 5. **Systemd Service**
```bash
# Copy service file
sudo cp kitchenware-api.service /etc/systemd/system/

# Enable and start service
sudo systemctl daemon-reload
sudo systemctl enable kitchenware-api
sudo systemctl start kitchenware-api
```

### 6. **Nginx Configuration**
```bash
# Copy Nginx config
sudo cp nginx.conf.example /etc/nginx/sites-available/kitchenware
sudo ln -s /etc/nginx/sites-available/kitchenware /etc/nginx/sites-enabled/
sudo rm /etc/nginx/sites-enabled/default

# Test configuration
sudo nginx -t

# Install SSL certificate
sudo apt install certbot python3-certbot-nginx
sudo certbot --nginx -d api.mpendaemall.com -d kitchenware.mpendaemall.com

# Restart Nginx
sudo systemctl restart nginx
```

## 🔍 Verification

### Check Services Status
```bash
# Check application service
sudo systemctl status kitchenware-api

# Check nginx
sudo systemctl status nginx

# Check PostgreSQL
sudo systemctl status postgresql

# Check Redis
sudo systemctl status redis-server
```

### Test Endpoints
```bash
# Test health endpoint
curl -k https://api.mpendaemall.com/health/

# Test API documentation
curl -k https://api.mpendaemall.com/api/docs/

# Test admin panel
curl -k https://api.mpendaemall.com/admin/
```

## 📊 Monitoring and Logs

### View Logs
```bash
# Application logs
sudo journalctl -u kitchenware-api -f

# Nginx access logs
sudo tail -f /var/log/nginx/kitchenware_access.log

# Nginx error logs
sudo tail -f /var/log/nginx/kitchenware_error.log

# PostgreSQL logs
sudo tail -f /var/log/postgresql/postgresql-*.log
```

### Performance Monitoring
```bash
# Check system resources
htop

# Check database connections
sudo -u postgres psql -c "SELECT count(*) FROM pg_stat_activity;"

# Check Redis status
redis-cli info stats
```

## 🔐 Security Checklist

### SSL/TLS Configuration
- ✅ **Forced HTTPS redirect**
- ✅ **HSTS headers**
- ✅ **Secure cookies**
- ✅ **CSP headers**

### Django Security
- ✅ **DEBUG = False**
- ✅ **Secure secret key**
- ✅ **CSRF protection**
- ✅ **XSS protection**

### Server Security
- ✅ **Firewall configuration** (allow 22, 80, 443)
- ✅ **Regular updates**
- ✅ **Limited user permissions**

## 🔄 Deployment Updates

### Update Application Code
```bash
# Pull latest changes
cd /var/www/kitchenware
sudo git pull origin main

# Install new dependencies
sudo venv/bin/pip install -r requirements.txt

# Run migrations
sudo venv/bin/python manage.py migrate

# Collect static files
sudo venv/bin/python manage.py collectstatic --noinput

# Restart application
sudo systemctl restart kitchenware-api
```

### Zero-Downtime Deployment
```bash
# Use supervisor for zero-downtime deployments
sudo apt install supervisor

# Configure supervisor with graceful reload
# This allows updating without dropping connections
```

## 🌍 DNS Configuration

### Required DNS Records
```
# A Records
api.mpendaemall.com     → Your server IP
kitchenware.mpendaemall.com → Your server IP (if serving frontend)

# AAAA Records (if using IPv6)
api.mpendaemall.com     → Your IPv6 address
kitchenware.mpendaemall.com → Your IPv6 address
```

## 🚨 Troubleshooting

### Common Issues

#### 1. **502 Bad Gateway**
```bash
# Check if gunicorn is running
sudo systemctl status kitchenware-api

# Check gunicorn logs
sudo journalctl -u kitchenware-api -f

# Restart application
sudo systemctl restart kitchenware-api
```

#### 2. **Static Files Not Loading**
```bash
# Recollect static files
sudo venv/bin/python manage.py collectstatic --noinput

# Check nginx static file configuration
sudo nginx -t
```

#### 3. **Database Connection Errors**
```bash
# Check PostgreSQL status
sudo systemctl status postgresql

# Test database connection
sudo -u www-data psql -h localhost -U kitchenware_user -d kitchenware_production
```

#### 4. **CORS Errors**
```bash
# Check CORS settings in Django settings
# Verify domain configuration in .env file
# Check nginx CORS headers
```

## 📱 API Endpoints

### Authentication
```bash
# Login
POST https://api.mpendaemall.com/api/authentication/login/

# Register  
POST https://api.mpendaemall.com/api/authentication/register/
```

### Enhanced My Sales API
```bash
# Daily sales with analytics
GET https://api.mpendaemall.com/api/sales/my_sales/?period=daily&start_date=2025-11-19&end_date=2025-11-19

# Search and filter
GET https://api.mpendaemall.com/api/sales/my_sales/?search=Customer&status=completed

# Weekly analytics
GET https://api.mpendaemall.com/api/sales/my_sales/?period=weekly
```

### Settings Management
```bash
# User profile
GET https://api.mpendaemall.com/api/settings/profile/

# User preferences
GET https://api.mpendaemall.com/api/settings/preferences/

# Change password
POST https://api.mpendaemall.com/api/settings/change-password/
```

## 🎯 Post-Deployment

### 1. **Test All Features**
- ✅ User authentication and registration
- ✅ Enhanced my_sales API with analytics
- ✅ Settings management endpoints
- ✅ Admin panel functionality
- ✅ Static file serving
- ✅ CORS for frontend integration

### 2. **Frontend Integration**
Your frontend at `https://kitchenware.mpendaemall.com` can now call:
```javascript
// API base URL
const API_BASE_URL = 'https://api.mpendaemall.com';

// Example API call
fetch(`${API_BASE_URL}/api/sales/my_sales/?period=daily`, {
  headers: {
    'Authorization': `Bearer ${token}`,
    'Content-Type': 'application/json'
  }
})
```

### 3. **Performance Optimization**
- ✅ **Redis caching** configured
- ✅ **Static file compression** with WhiteNoise
- ✅ **Database connection pooling**
- ✅ **Nginx gzip compression**

## 🎉 Success!

Your KitchenWare API is now production-ready with:

- **🌐 Live at**: `https://api.mpendaemall.com`
- **📊 Admin**: `https://api.mpendaemall.com/admin/`
- **📚 Docs**: `https://api.mpendaemall.com/api/docs/`
- **🔒 SSL/HTTPS**: Fully configured
- **🌍 CORS**: Configured for `kitchenware.mpendaemall.com`
- **📈 Analytics**: Enhanced my_sales API ready
- **⚙️ Settings**: Complete management system
- **🔐 Security**: Production-grade configuration

The enhanced my_sales API with all the analytics features you requested is now live and ready for your frontend integration! 🚀✨