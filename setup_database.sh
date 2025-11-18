#!/bin/bash

# Database Setup Script for KitchenWare API
echo "🗄️ Setting up PostgreSQL database for KitchenWare API..."

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

print_status() {
    echo -e "${GREEN}[INFO]${NC} $1"
}

print_warning() {
    echo -e "${YELLOW}[WARNING]${NC} $1"
}

print_error() {
    echo -e "${RED}[ERROR]${NC} $1"
}

# Check if PostgreSQL is installed and running
print_status "Checking PostgreSQL installation..."
if ! command -v psql &> /dev/null; then
    print_error "PostgreSQL is not installed!"
    print_status "Installing PostgreSQL..."
    sudo apt update
    sudo apt install -y postgresql postgresql-contrib
fi

# Start PostgreSQL service
print_status "Starting PostgreSQL service..."
sudo systemctl start postgresql
sudo systemctl enable postgresql

# Wait for PostgreSQL to be ready
sleep 5

# Create database and user
print_status "Creating database and user..."

# Generate a secure password if not provided
DB_PASSWORD=${DB_PASSWORD:-$(openssl rand -base64 32)}

sudo -u postgres psql << EOF
-- Drop database and user if they exist (for fresh setup)
DROP DATABASE IF EXISTS kitchenware;
DROP USER IF EXISTS kitchenware_user;

-- Create new database and user
CREATE DATABASE kitchenware;
CREATE USER kitchenware_user WITH PASSWORD '$DB_PASSWORD';

-- Grant all privileges on database
GRANT ALL PRIVILEGES ON DATABASE kitchenware TO kitchenware_user;
ALTER USER kitchenware_user CREATEDB;

-- Grant privileges on schema
\c kitchenware;
GRANT ALL ON SCHEMA public TO kitchenware_user;
GRANT ALL PRIVILEGES ON ALL TABLES IN SCHEMA public TO kitchenware_user;
GRANT ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public TO kitchenware_user;

-- Set default privileges for future tables
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON TABLES TO kitchenware_user;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON SEQUENCES TO kitchenware_user;

\q
EOF

if [ $? -eq 0 ]; then
    print_status "Database setup completed successfully!"
    print_status "Database: kitchenware"
    print_status "User: kitchenware_user"
    print_status "Password: $DB_PASSWORD"
    print_warning "Please update your .env file with these credentials!"
    
    # Create a credentials file
    cat > /tmp/db_credentials.txt << EOF
DB_NAME=kitchenware
DB_USER=kitchenware_user
DB_PASSWORD=$DB_PASSWORD
DB_HOST=localhost
DB_PORT=5432
EOF
    
    print_status "Database credentials saved to /tmp/db_credentials.txt"
else
    print_error "Database setup failed!"
    exit 1
fi

# Configure PostgreSQL for local connections
print_status "Configuring PostgreSQL for local connections..."

# Backup original configs
sudo cp /etc/postgresql/*/main/pg_hba.conf /etc/postgresql/*/main/pg_hba.conf.backup
sudo cp /etc/postgresql/*/main/postgresql.conf /etc/postgresql/*/main/postgresql.conf.backup

# Update pg_hba.conf to allow local connections
PG_VERSION=$(sudo -u postgres psql -t -c "SELECT version();" | grep -o '[0-9]\+\.[0-9]\+' | head -1)
PG_HBA_CONF="/etc/postgresql/$PG_VERSION/main/pg_hba.conf"

# Add local connection rules
sudo sed -i '/^local.*all.*postgres.*peer/a local   kitchenware     kitchenware_user                     md5' "$PG_HBA_CONF"
sudo sed -i '/^host.*all.*all.*127.0.0.1\/32.*ident/c host    all             all             127.0.0.1/32            md5' "$PG_HBA_CONF"

# Restart PostgreSQL to apply changes
print_status "Restarting PostgreSQL..."
sudo systemctl restart postgresql

# Test connection
print_status "Testing database connection..."
if PGPASSWORD="$DB_PASSWORD" psql -h localhost -U kitchenware_user -d kitchenware -c "\dt" &> /dev/null; then
    print_status "✅ Database connection test successful!"
else
    print_error "❌ Database connection test failed!"
    print_warning "Check your PostgreSQL configuration and credentials."
fi

print_status "Database setup script completed!"
echo ""
print_warning "Next steps:"
echo "1. Copy the credentials from /tmp/db_credentials.txt to your .env file"
echo "2. Run: python manage.py migrate"
echo "3. Run: python manage.py collectstatic --noinput"
echo "4. Restart your application: sudo systemctl restart gunicorn-api"