# KitchenWare Stock Management System - API Testing Guide

## Table of Contents
1. [Initial Setup](#initial-setup)
2. [Authentication](#authentication)
3. [API Endpoints with Examples](#api-endpoints-with-examples)
4. [Testing Workflow](#testing-workflow)
5. [Error Handling](#error-handling)
6. [Postman Environment Setup](#postman-environment-setup)
7. [Admin Export Functionality](#admin-export-functionality)

---

## Initial Setup

### Prerequisites
- Python 3.11+
- PostgreSQL 14+
- Redis (optional, for caching)
- Django 4.2+
- Django REST Framework

### Installation Steps

\`\`\`bash
# 1. Clone the project
git clone <repository-url>
cd kitchenware-backend

# 2. Create virtual environment
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate

# 3. Install dependencies
pip install -r requirements.txt

# 4. Create .env file
cp .env.example .env
# Edit .env with your database credentials

# 5. Run migrations
python manage.py makemigrations
python manage.py migrate

# 6. Create superuser
python manage.py createsuperuser
# Email: admin@kitchenware.co.tz
# Username: admin
# Password: YourSecurePassword123

# 7. Load sample data (optional)
python manage.py loaddata initial_categories.json

# 8. Run development server
python manage.py runserver
\`\`\`

### Base URL
\`\`\`
http://localhost:8000
\`\`\`

---

## Authentication

### Login Endpoint

**Endpoint:** `POST /api/auth/login/`

**Request Headers:**
\`\`\`json
{
  "Content-Type": "application/json"
}
\`\`\`

**Request Body:**
\`\`\`json
{
  "email": "admin@kitchenware.co.tz",
  "password": "YourSecurePassword123"
}
\`\`\`

**Response (Success - 200):**
\`\`\`json
{
  "access": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
  "refresh": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
  "user": {
    "id": 1,
    "email": "admin@kitchenware.co.tz",
    "name": "Admin User",
    "role": "admin"
  }
}
\`\`\`

**Response (Error - 401):**
\`\`\`json
{
  "success": false,
  "status_code": 401,
  "error": {
    "code": "AUTHENTICATION_REQUIRED",
    "message": "No active account found with the given credentials"
  }
}
\`\`\`

### Token Refresh

**Endpoint:** `POST /api/auth/refresh/`

**Request Body:**
\`\`\`json
{
  "refresh": "your-refresh-token-here"
}
\`\`\`

**Response:**
\`\`\`json
{
  "access": "new-access-token-here"
}
\`\`\`

### Setting Authorization Header

In Postman, for every request after login:
- Go to **Headers** tab
- Add key: `Authorization`
- Add value: `Bearer {access_token}`

Or use the **Authorization** tab:
- Type: `Bearer Token`
- Token: `{access_token}`

---

## API Endpoints with Examples

### 1. USER MANAGEMENT ENDPOINTS

#### 1.1 List All Users (Admin Only)

**Endpoint:** `GET /api/users/`

**Headers:**
\`\`\`
Authorization: Bearer {access_token}
Content-Type: application/json
\`\`\`

**Query Parameters:**
\`\`\`
?search=john
?role=seller
?is_active=true
?ordering=-created_at
\`\`\`

**Response (200):**
\`\`\`json
{
  "count": 25,
  "next": "http://localhost:8000/api/users/?page=2",
  "previous": null,
  "results": [
    {
      "id": 1,
      "email": "admin@kitchenware.co.tz",
      "username": "admin",
      "first_name": "Admin",
      "last_name": "User",
      "role": "admin",
      "phone": "+255789012345",
      "is_active": true,
      "created_at": "2024-01-15T10:30:00Z"
    },
    {
      "id": 2,
      "email": "seller1@kitchenware.co.tz",
      "username": "seller1",
      "first_name": "John",
      "last_name": "Doe",
      "role": "seller",
      "phone": "+255712345678",
      "employee_id": "EMP001",
      "department": "Sales",
      "hire_date": "2023-06-01",
      "salary": 1500000.00,
      "commission_rate": 5.00,
      "total_sales": 45000000.00,
      "is_active": true,
      "created_at": "2024-01-20T14:20:00Z"
    }
  ]
}
\`\`\`

#### 1.2 Create New User (Admin Only)

**Endpoint:** `POST /api/users/`

**Request Body - Admin User:**
\`\`\`json
{
  "email": "new-admin@kitchenware.co.tz",
  "username": "newadmin",
  "first_name": "New",
  "last_name": "Admin",
  "password": "SecurePassword123!",
  "role": "admin",
  "phone": "+255789012345",
  "is_active": true
}
\`\`\`

**Request Body - Seller User:**
\`\`\`json
{
  "email": "newseller@kitchenware.co.tz",
  "username": "newseller",
  "first_name": "Jane",
  "last_name": "Smith",
  "password": "SecurePassword123!",
  "role": "seller",
  "phone": "+255712345679",
  "employee_id": "EMP002",
  "department": "Sales",
  "hire_date": "2024-01-15",
  "salary": 1200000.00,
  "commission_rate": 5.50,
  "is_active": true
}
\`\`\`

**Response (201):**
\`\`\`json
{
  "id": 3,
  "email": "newseller@kitchenware.co.tz",
  "username": "newseller",
  "first_name": "Jane",
  "last_name": "Smith",
  "role": "seller",
  "phone": "+255712345679",
  "employee_id": "EMP002",
  "department": "Sales",
  "hire_date": "2024-01-15",
  "salary": 1200000.00,
  "commission_rate": 5.50,
  "total_sales": 0.00,
  "is_active": true,
  "created_at": "2024-01-25T11:45:00Z"
}
\`\`\`

#### 1.3 Get Current User Profile

**Endpoint:** `GET /api/users/me/`

**Response:**
\`\`\`json
{
  "id": 1,
  "email": "admin@kitchenware.co.tz",
  "username": "admin",
  "first_name": "Admin",
  "last_name": "User",
  "role": "admin",
  "phone": "+255789012345",
  "address": "Dar es Salaam, Tanzania",
  "is_active": true,
  "avatar": null,
  "created_at": "2024-01-15T10:30:00Z"
}
\`\`\`

#### 1.4 Update User Profile

**Endpoint:** `PUT /api/users/me/`

**Request Body:**
\`\`\`json
{
  "first_name": "Admin",
  "last_name": "Updated",
  "phone": "+255789012346",
  "address": "New Address, Dar es Salaam"
}
\`\`\`

**Response (200):**
\`\`\`json
{
  "id": 1,
  "email": "admin@kitchenware.co.tz",
  "first_name": "Admin",
  "last_name": "Updated",
  "phone": "+255789012346",
  "address": "New Address, Dar es Salaam",
  "is_active": true
}
\`\`\`

#### 1.5 Get User by ID

**Endpoint:** `GET /api/users/1/`

**Response:**
\`\`\`json
{
  "id": 1,
  "email": "admin@kitchenware.co.tz",
  "username": "admin",
  "first_name": "Admin",
  "last_name": "User",
  "role": "admin",
  "phone": "+255789012345",
  "is_active": true,
  "created_at": "2024-01-15T10:30:00Z",
  "updated_at": "2024-01-25T12:00:00Z"
}
\`\`\`

#### 1.6 Update User (Admin Only)

**Endpoint:** `PUT /api/users/2/`

**Request Body:**
\`\`\`json
{
  "first_name": "John",
  "last_name": "Updated",
  "phone": "+255712345678",
  "salary": 1500000.00,
  "commission_rate": 6.00,
  "is_active": true
}
\`\`\`

#### 1.7 List Sellers (Admin Only)

**Endpoint:** `GET /api/users/sellers/`

**Response:**
\`\`\`json
{
  "count": 5,
  "results": [
    {
      "id": 2,
      "email": "seller1@kitchenware.co.tz",
      "first_name": "John",
      "last_name": "Doe",
      "employee_id": "EMP001",
      "department": "Sales",
      "salary": 1500000.00,
      "commission_rate": 5.00,
      "total_sales": 45000000.00,
      "is_active": true
    }
  ]
}
\`\`\`

---

### 2. CATEGORY ENDPOINTS

#### 2.1 List All Categories

**Endpoint:** `GET /api/categories/`

**Query Parameters:**
\`\`\`
?search=kitchenware
?is_active=true
?ordering=name
\`\`\`

**Response:**
\`\`\`json
{
  "count": 8,
  "results": [
    {
      "id": 1,
      "name": "Cookware",
      "description": "Cooking pots, pans, and related items",
      "parent": null,
      "is_active": true,
      "sort_order": 1,
      "created_at": "2024-01-10T09:00:00Z"
    },
    {
      "id": 2,
      "name": "Baking",
      "description": "Baking molds, trays, and accessories",
      "parent": null,
      "is_active": true,
      "sort_order": 2,
      "created_at": "2024-01-10T09:15:00Z"
    },
    {
      "id": 3,
      "name": "Cutlery",
      "description": "Knives, forks, spoons, and utensils",
      "parent": null,
      "is_active": true,
      "sort_order": 3,
      "created_at": "2024-01-10T09:30:00Z"
    }
  ]
}
\`\`\`

#### 2.2 Create Category (Admin Only)

**Endpoint:** `POST /api/categories/`

**Request Body:**
\`\`\`json
{
  "name": "Non-Stick Cookware",
  "description": "Non-stick pots and pans for easy cooking",
  "parent": 1,
  "is_active": true,
  "sort_order": 1
}
\`\`\`

**Response (201):**
\`\`\`json
{
  "id": 4,
  "name": "Non-Stick Cookware",
  "description": "Non-stick pots and pans for easy cooking",
  "parent": 1,
  "is_active": true,
  "sort_order": 1,
  "created_at": "2024-01-25T13:00:00Z"
}
\`\`\`

#### 2.3 Get Category by ID

**Endpoint:** `GET /api/categories/1/`

**Response:**
\`\`\`json
{
  "id": 1,
  "name": "Cookware",
  "description": "Cooking pots, pans, and related items",
  "parent": null,
  "is_active": true,
  "sort_order": 1,
  "created_at": "2024-01-10T09:00:00Z",
  "updated_at": "2024-01-25T13:00:00Z"
}
\`\`\`

#### 2.4 Update Category (Admin Only)

**Endpoint:** `PUT /api/categories/1/`

**Request Body:**
\`\`\`json
{
  "name": "Cookware & Pots",
  "description": "Updated description",
  "sort_order": 2,
  "is_active": true
}
\`\`\`

#### 2.5 Delete Category (Admin Only)

**Endpoint:** `DELETE /api/categories/4/`

**Response:** 204 No Content

---

### 3. PRODUCT ENDPOINTS

#### 3.1 List All Products

**Endpoint:** `GET /api/products/`

**Query Parameters:**
\`\`\`
?search=pot
?category=1
?min_price=10000
?max_price=500000
?in_stock=true
?ordering=-created_at
\`\`\`

**Response:**
\`\`\`json
{
  "count": 45,
  "next": "http://localhost:8000/api/products/?page=2",
  "results": [
    {
      "id": 1,
      "name": "Stainless Steel Cooking Pot 5L",
      "description": "Heavy-duty stainless steel pot for cooking",
      "sku": "POT-001",
      "category": {
        "id": 1,
        "name": "Cookware"
      },
      "price": 125000.00,
      "stock": 50,
      "min_stock": 10,
      "unit": "pcs",
      "is_active": true,
      "primary_image": "http://localhost:8000/media/products/pot-001.jpg",
      "weight": 2.5,
      "dimensions": "30cm x 25cm x 20cm",
      "material": "Stainless Steel",
      "brand": "Premium Cookware",
      "supplier": "Supplier A",
      "created_at": "2024-01-15T10:00:00Z"
    },
    {
      "id": 2,
      "name": "Non-Stick Frying Pan 30cm",
      "description": "Non-stick frying pan perfect for everyday cooking",
      "sku": "PAN-002",
      "category": {
        "id": 1,
        "name": "Cookware"
      },
      "price": 85000.00,
      "stock": 35,
      "min_stock": 5,
      "unit": "pcs",
      "is_active": true,
      "primary_image": "http://localhost:8000/media/products/pan-002.jpg",
      "weight": 1.8,
      "dimensions": "30cm x 3cm x 5cm",
      "material": "Aluminum with Non-Stick Coating",
      "brand": "EasyChef",
      "supplier": "Supplier B",
      "created_at": "2024-01-16T11:30:00Z"
    }
  ]
}
\`\`\`

#### 3.2 Create Product (Admin Only)

**Endpoint:** `POST /api/products/`

**Request Body:**
\`\`\`json
{
  "name": "Glass Mixing Bowl Set",
  "description": "Set of 3 glass mixing bowls for food preparation",
  "sku": "BOWL-003",
  "category": 1,
  "price": 45000.00,
  "cost_price": 30000.00,
  "stock": 100,
  "min_stock": 20,
  "max_stock": 200,
  "unit": "set",
  "is_active": true,
  "barcode": "1234567890123",
  "weight": 1.5,
  "length": 25,
  "width": 25,
  "height": 15,
  "material": "Borosilicate Glass",
  "brand": "KitchenMaster",
  "supplier": "Local Supplier"
}
\`\`\`

**Response (201):**
\`\`\`json
{
  "id": 46,
  "name": "Glass Mixing Bowl Set",
  "description": "Set of 3 glass mixing bowls for food preparation",
  "sku": "BOWL-003",
  "category": 1,
  "price": 45000.00,
  "cost_price": 30000.00,
  "stock": 100,
  "min_stock": 20,
  "max_stock": 200,
  "unit": "set",
  "is_active": true,
  "barcode": "1234567890123",
  "weight": 1.5,
  "length": 25,
  "width": 25,
  "height": 15,
  "material": "Borosilicate Glass",
  "brand": "KitchenMaster",
  "supplier": "Local Supplier",
  "created_at": "2024-01-25T14:30:00Z"
}
\`\`\`

#### 3.3 Get Product by ID

**Endpoint:** `GET /api/products/1/`

**Response:**
\`\`\`json
{
  "id": 1,
  "name": "Stainless Steel Cooking Pot 5L",
  "description": "Heavy-duty stainless steel pot for cooking",
  "sku": "POT-001",
  "category": {
    "id": 1,
    "name": "Cookware"
  },
  "price": 125000.00,
  "cost_price": 80000.00,
  "stock": 50,
  "min_stock": 10,
  "max_stock": 200,
  "unit": "pcs",
  "is_active": true,
  "barcode": "9876543210123",
  "weight": 2.5,
  "length": 30,
  "width": 25,
  "height": 20,
  "material": "Stainless Steel",
  "brand": "Premium Cookware",
  "supplier": "Supplier A",
  "images": [
    {
      "id": 1,
      "image": "http://localhost:8000/media/products/pot-001-front.jpg",
      "is_primary": true,
      "alt_text": "Front view of cooking pot"
    },
    {
      "id": 2,
      "image": "http://localhost:8000/media/products/pot-001-side.jpg",
      "is_primary": false,
      "alt_text": "Side view of cooking pot"
    }
  ],
  "created_by": {
    "id": 1,
    "name": "Admin User"
  },
  "created_at": "2024-01-15T10:00:00Z",
  "updated_at": "2024-01-25T14:45:00Z"
}
\`\`\`

#### 3.4 Update Product (Admin Only)

**Endpoint:** `PUT /api/products/1/`

**Request Body:**
\`\`\`json
{
  "name": "Premium Stainless Steel Cooking Pot 5L",
  "price": 135000.00,
  "cost_price": 85000.00,
  "stock": 55,
  "min_stock": 15,
  "description": "Updated heavy-duty stainless steel pot for cooking"
}
\`\`\`

#### 3.5 Upload Product Images (Admin Only)

**Endpoint:** `POST /api/products/1/upload_images/`

**Request Type:** Form Data (multipart/form-data)

**Fields:**
- `images` (file): Select multiple image files

**Response:**
\`\`\`json
[
  {
    "id": 5,
    "image": "http://localhost:8000/media/products/pot-001-new.jpg",
    "is_primary": true,
    "alt_text": ""
  },
  {
    "id": 6,
    "image": "http://localhost:8000/media/products/pot-001-detail.jpg",
    "is_primary": false,
    "alt_text": ""
  }
]
\`\`\`

#### 3.6 List Low Stock Products

**Endpoint:** `GET /api/products/low_stock/`

**Response:**
\`\`\`json
[
  {
    "id": 3,
    "name": "Ceramic Knife Set",
    "sku": "KNIFE-003",
    "stock": 8,
    "min_stock": 10,
    "price": 95000.00,
    "category": {
      "id": 3,
      "name": "Cutlery"
    }
  },
  {
    "id": 7,
    "name": "Baking Sheet Tray",
    "sku": "TRAY-001",
    "stock": 3,
    "min_stock": 5,
    "price": 35000.00,
    "category": {
      "id": 2,
      "name": "Baking"
    }
  }
]
\`\`\`

#### 3.7 Get Product Analytics (Admin Only)

**Endpoint:** `GET /api/products/analytics/`

**Response:**
\`\`\`json
{
  "total_products": 45,
  "total_selling_value": 5625000.00,
  "total_cost_value": 3750000.00,
  "total_profit_value": 1875000.00,
  "low_stock_count": 8,
  "out_of_stock_count": 2,
  "average_profit_margin": 45.5
}
\`\`\`

#### 3.8 Delete Product (Admin Only)

**Endpoint:** `DELETE /api/products/46/`

**Response:** 204 No Content

---

### 4. SALES/POS ENDPOINTS

#### 4.1 List All Sales

**Endpoint:** `GET /api/sales/`

**Query Parameters (Admin):**
\`\`\`
?search=RCP-20240125
?status=completed
?seller=2
?ordering=-created_at
?start_date=2024-01-01
?end_date=2024-01-31
\`\`\`

**Response:**
\`\`\`json
{
  "count": 23,
  "next": "http://localhost:8000/api/sales/?page=2",
  "results": [
    {
      "id": 1,
      "seller": {
        "id": 2,
        "name": "John Doe"
      },
      "customer_name": "Hassan Ahmed",
      "customer_phone": "+255654321098",
      "receipt_number": "RCP-20240125-0001",
      "subtotal": 350000.00,
      "tax": 35000.00,
      "discount": 0.00,
      "total": 385000.00,
      "payment_method": "cash",
      "cash_received": 400000.00,
      "change_amount": 15000.00,
      "status": "completed",
      "notes": "Regular customer",
      "items_count": 3,
      "created_at": "2024-01-25T15:30:00Z"
    }
  ]
}
\`\`\`

#### 4.2 Create New Sale

**Endpoint:** `POST /api/sales/`

**Authentication Required:** Bearer token (seller or admin role)

**Required Fields:** 
- `subtotal` (decimal): Total before tax and discount
- `total` (decimal): Final total amount
- `items` (array): List of sale items with product, quantity, and pricing

**Auto-populated Fields:**
- `seller`: Automatically set from authenticated user
- `receipt_number`: Auto-generated (format: RCP-YYYYMMDD-XXXXX)
- `status`: Defaults to 'pending'

**Request Body:**
\`\`\`json
{
  "customer_name": "Hassan Ahmed",
  "customer_phone": "+255654321098",
  "subtotal": 335000.00,
  "tax": 33500.00,
  "discount": 10000.00,
  "total": 358500.00,
  "payment_method": "cash",
  "notes": "Regular customer",
  "items": [
    {
      "product": 1,
      "quantity": 2,
      "unit_price": 125000.00,
      "discount": 0.00,
      "total_price": 250000.00
    },
    {
      "product": 2,
      "quantity": 1,
      "unit_price": 85000.00,
      "discount": 10000.00,
      "total_price": 75000.00
    }
  ]
}
\`\`\`

**Simple Test Example (Minimal Required Fields):**
\`\`\`json
{
  "customer_name": "Test Customer",
  "customer_phone": "+255700000000",
  "subtotal": 125000.00,
  "tax": 12500.00,
  "discount": 0.00,
  "total": 137500.00,
  "payment_method": "cash",
  "items": [
    {
      "product": 1,
      "quantity": 1,
      "unit_price": 125000.00,
      "discount": 0.00,
      "total_price": 125000.00
    }
  ]
}
\`\`\`

**Response (201):**
\`\`\`json
{
  "id": 24,
  "seller": 2,
  "customer_name": "Hassan Ahmed",
  "customer_phone": "+255654321098",
  "receipt_number": "RCP-20240125-0024",
  "subtotal": 335000.00,
  "tax": 33500.00,
  "discount": 10000.00,
  "total": 358500.00,
  "payment_method": "cash",
  "cash_received": null,
  "change_amount": null,
  "status": "pending",
  "notes": "Regular customer",
  "items": [
    {
      "id": 45,
      "product": {
        "id": 1,
        "name": "Stainless Steel Cooking Pot 5L"
      },
      "quantity": 2,
      "unit_price": 125000.00,
      "total_price": 250000.00,
      "discount": 0.00
    },
    {
      "id": 46,
      "product": {
        "id": 2,
        "name": "Non-Stick Frying Pan 30cm"
      },
      "quantity": 1,
      "unit_price": 85000.00,
      "total_price": 75000.00,
      "discount": 10000.00
    }
  ],
  "created_at": "2024-01-25T15:45:00Z"
}
\`\`\`

#### 4.3 Get Sale by ID

**Endpoint:** `GET /api/sales/1/`

**Response:**
\`\`\`json
{
  "id": 1,
  "seller": {
    "id": 2,
    "name": "John Doe",
    "employee_id": "EMP001"
  },
  "customer_name": "Hassan Ahmed",
  "customer_phone": "+255654321098",
  "receipt_number": "RCP-20240125-0001",
  "subtotal": 350000.00,
  "tax": 35000.00,
  "discount": 0.00,
  "total": 385000.00,
  "payment_method": "cash",
  "cash_received": 400000.00,
  "change_amount": 15000.00,
  "status": "completed",
  "notes": "Regular customer",
  "items": [
    {
      "id": 1,
      "product": {
        "id": 1,
        "name": "Stainless Steel Cooking Pot 5L",
        "sku": "POT-001"
      },
      "quantity": 2,
      "unit_price": 125000.00,
      "total_price": 250000.00,
      "discount": 0.00
    },
    {
      "id": 2,
      "product": {
        "id": 2,
        "name": "Non-Stick Frying Pan 30cm",
        "sku": "PAN-002"
      },
      "quantity": 1,
      "unit_price": 85000.00,
      "total_price": 85000.00,
      "discount": 0.00
    }
  ],
  "created_at": "2024-01-25T15:30:00Z",
  "updated_at": "2024-01-25T15:32:00Z"
}
\`\`\`

#### 4.4 Complete Sale / Process Payment

**Endpoint:** `POST /api/sales/1/complete/`

**Request Body:**
\`\`\`json
{
  "cash_received": 400000.00
}
\`\`\`

**Response:**
\`\`\`json
{
  "id": 1,
  "receipt_number": "RCP-20240125-0001",
  "total": 385000.00,
  "cash_received": 400000.00,
  "change_amount": 15000.00,
  "status": "completed",
  "message": "Sale completed successfully. Change: TZS 15,000.00"
}
\`\`\`

#### 4.5 Update Sale Status

**Endpoint:** `PUT /api/sales/1/`

**Authentication Required:** Bearer token (seller or admin role)

**Note:** Sellers can only update their own sales. Admins can update any sale.

**Request Body (Status Update):**
\`\`\`json
{
  "status": "completed"
}
\`\`\`

**Request Body (Full Update):**
\`\`\`json
{
  "customer_name": "Hassan Ahmed Updated",
  "customer_phone": "+255654321099",
  "subtotal": 350000.00,
  "tax": 35000.00,
  "discount": 5000.00,
  "total": 380000.00,
  "payment_method": "card",
  "cash_received": 380000.00,
  "change_amount": 0.00,
  "status": "completed",
  "notes": "Customer requested receipt by email"
}
\`\`\`

**Response (200):**
\`\`\`json
{
  "id": 1,
  "seller": {
    "id": 2,
    "name": "John Doe"
  },
  "customer_name": "Hassan Ahmed Updated",
  "customer_phone": "+255654321099",
  "receipt_number": "RCP-20240125-0001",
  "subtotal": 350000.00,
  "tax": 35000.00,
  "discount": 5000.00,
  "total": 380000.00,
  "payment_method": "card",
  "cash_received": 380000.00,
  "change_amount": 0.00,
  "status": "completed",
  "notes": "Customer requested receipt by email",
  "items_count": 3,
  "created_at": "2024-01-25T15:30:00Z",
  "updated_at": "2024-01-25T16:45:00Z"
}
\`\`\`

**Response (403 - Permission Denied):**
\`\`\`json
{
  "success": false,
  "status_code": 403,
  "error": {
    "code": "PERMISSION_DENIED",
    "message": "You can only update your own sales."
  }
}
\`\`\`

**Response (400 - Validation Error):**
\`\`\`json
{
  "success": false,
  "status_code": 400,
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "Validation failed for one or more fields",
    "field_errors": {
      "status": ["Select a valid choice. 'invalid_status' is not one of the available choices."],
      "total": ["Ensure this value is greater than 0."]
    }
  }
}
\`\`\`

#### 4.6 Get Current Seller's Sales

**Endpoint:** `GET /api/sales/my_sales/`

**Response:**
\`\`\`json
{
  "count": 15,
  "results": [
    {
      "id": 24,
      "customer_name": "Hassan Ahmed",
      "receipt_number": "RCP-20240125-0024",
      "total": 358500.00,
      "status": "completed",
      "items_count": 2,
      "created_at": "2024-01-25T15:45:00Z"
    }
  ]
}
\`\`\`

#### 4.7 Cancel Sale

**Endpoint:** `DELETE /api/sales/24/`

**Response:** 204 No Content

---

### 5. REPORTS ENDPOINTS

#### 5.1 Dashboard Statistics (Admin Only)

**Endpoint:** `GET /api/reports/dashboard/`

**Response:**
\`\`\`json
{
  "total_sales_today": 3,
  "total_revenue_today": 1150000.00,
  "total_products": 45,
  "low_stock_count": 8,
  "out_of_stock_count": 2,
  "total_sellers": 5,
  "total_revenue_this_month": 28500000.00,
  "top_products": [
    {
      "id": 1,
      "name": "Stainless Steel Cooking Pot 5L",
      "quantity_sold": 125,
      "revenue": 15625000.00
    },
    {
      "id": 2,
      "name": "Non-Stick Frying Pan 30cm",
      "quantity_sold": 98,
      "revenue": 8330000.00
    }
  ],
  "sales_by_status": {
    "completed": 45,
    "pending": 3,
    "cancelled": 2,
    "refunded": 1
  }
}
\`\`\`

#### 5.2 Sales Reports (Admin Only)

**Endpoint:** `GET /api/reports/sales/`

**Query Parameters:**
\`\`\`
?start_date=2024-01-01
?end_date=2024-01-31
?seller_id=2
?period=monthly
\`\`\`

**Response:**
\`\`\`json
{
  "period": "January 2024",
  "total_sales_count": 45,
  "total_revenue": 28500000.00,
  "total_discount": 450000.00,
  "total_tax": 2850000.00,
  "average_transaction": 633333.33,
  "daily_sales": [
    {
      "date": "2024-01-25",
      "sales_count": 8,
      "revenue": 3200000.00,
      "average_transaction": 400000.00
    },
    {
      "date": "2024-01-24",
      "sales_count": 6,
      "revenue": 2400000.00,
      "average_transaction": 400000.00
    }
  ]
}
\`\`\`

#### 5.3 Inventory Reports (Admin Only)

**Endpoint:** `GET /api/reports/inventory/`

**Response:**
\`\`\`json
{
  "total_products": 45,
  "total_stock_value": 5625000.00,
  "total_cost_value": 3750000.00,
  "potential_profit": 1875000.00,
  "low_stock_items": 8,
  "out_of_stock_items": 2,
  "stock_by_category": [
    {
      "category": "Cookware",
      "total_items": 12,
      "total_quantity": 450,
      "stock_value": 2250000.00
    },
    {
      "category": "Baking",
      "total_items": 8,
      "total_quantity": 280,
      "stock_value": 1400000.00
    }
  ],
  "low_stock_products": [
    {
      "id": 3,
      "name": "Ceramic Knife Set",
      "sku": "KNIFE-003",
      "current_stock": 8,
      "min_stock": 10,
      "stock_status": "low"
    }
  ]
}
\`\`\`

#### 5.4 Seller Performance Report (Admin Only)

**Endpoint:** `GET /api/reports/sellers/`

**Query Parameters:**
\`\`\`
?start_date=2024-01-01
?end_date=2024-01-31
?ordering=-total_sales
\`\`\`

**Response:**
\`\`\`json
{
  "count": 5,
  "results": [
    {
      "id": 2,
      "name": "John Doe",
      "employee_id": "EMP001",
      "total_sales": 15,
      "total_revenue": 6500000.00,
      "average_transaction": 433333.33,
      "commission_rate": 5.00,
      "commission_earned": 325000.00,
      "top_product": "Stainless Steel Cooking Pot 5L",
      "top_product_sales": 8
    },
    {
      "id": 3,
      "name": "Jane Smith",
      "employee_id": "EMP002",
      "total_sales": 12,
      "total_revenue": 5200000.00,
      "average_transaction": 433333.33,
      "commission_rate": 5.50,
      "commission_earned": 286000.00,
      "top_product": "Non-Stick Frying Pan 30cm",
      "top_product_sales": 6
    }
  ]
}
\`\`\`

---

### 6. NOTIFICATIONS ENDPOINTS

#### 6.1 List User Notifications

**Endpoint:** `GET /api/notifications/`

**Query Parameters:**
\`\`\`
?is_read=false
?type=warning
?ordering=-created_at
\`\`\`

**Response:**
\`\`\`json
{
  "count": 12,
  "results": [
    {
      "id": 1,
      "title": "Low Stock Alert",
      "message": "Ceramic Knife Set is running low (8 units remaining)",
      "type": "warning",
      "is_read": false,
      "action_url": "/admin/inventory",
      "created_at": "2024-01-25T16:30:00Z"
    },
    {
      "id": 2,
      "title": "Sale Completed",
      "message": "Sale #RCP-20240125-0001 completed successfully for TZS 385,000.00",
      "type": "success",
      "is_read": false,
      "action_url": "/admin/sales/1",
      "created_at": "2024-01-25T15:32:00Z"
    },
    {
      "id": 3,
      "title": "New User Created",
      "message": "New seller account created: Jane Smith (jane@example.com)",
      "type": "info",
      "is_read": true,
      "action_url": "/admin/users/3",
      "created_at": "2024-01-25T14:15:00Z"
    }
  ]
}
\`\`\`

#### 6.2 Mark Notification as Read

**Endpoint:** `PUT /api/notifications/1/read/`

**Response:**
\`\`\`json
{
  "id": 1,
  "title": "Low Stock Alert",
  "message": "Ceramic Knife Set is running low (8 units remaining)",
  "is_read": true
}
\`\`\`

#### 6.3 Mark All Notifications as Read

**Endpoint:** `PUT /api/notifications/mark_all_read/`

**Response:**
\`\`\`json
{
  "message": "All notifications marked as read",
  "count": 5
}
\`\`\`

#### 6.4 Create Notification (Admin Only)

**Endpoint:** `POST /api/notifications/`

**Request Body:**
\`\`\`json
{
  "user": 2,
  "title": "System Maintenance",
  "message": "System maintenance scheduled for tonight at 10 PM",
  "type": "info",
  "action_url": "/announcements"
}
\`\`\`

#### 6.5 Delete Notification

**Endpoint:** `DELETE /api/notifications/1/`

**Response:** 204 No Content

---

## Testing Workflow

### Recommended Testing Order

1. **Authentication Flow**
   - Login with admin credentials
   - Copy the access token
   - Use token in subsequent requests

2. **Setup Categories**
   - Create base categories (Cookware, Baking, Cutlery, etc.)

3. **Add Products**
   - Create products in each category
   - Upload product images
   - Verify product analytics

4. **Create Sellers**
   - Create seller accounts
   - Verify seller can view products

5. **Process Sales**
   - Create sales as seller
   - Complete sales with payment
   - Verify inventory is updated

6. **Generate Reports**
   - View dashboard stats
   - Review sales reports
   - Check inventory reports

7. **Test Notifications**
   - View system notifications
   - Mark notifications as read

### Sample Testing Sequence

\`\`\`bash
# 1. Login
POST http://localhost:8000/api/auth/login/
# Response contains: access token

# 2. Create Category
POST http://localhost:8000/api/categories/
Authorization: Bearer {access_token}

# 3. Create Product
POST http://localhost:8000/api/products/
Authorization: Bearer {access_token}

# 4. Create Sale
POST http://localhost:8000/api/sales/
Authorization: Bearer {access_token}

# 5. Complete Sale
POST http://localhost:8000/api/sales/1/complete/
Authorization: Bearer {access_token}

# 6. View Dashboard
GET http://localhost:8000/api/reports/dashboard/
Authorization: Bearer {access_token}
\`\`\`

---

## Common Sales API Issues & Solutions

### Issue: Required Field Errors
**Error:**
```json
{
    "subtotal": ["This field is required."],
    "total": ["This field is required."],
    "receipt_number": ["This field is required."],
    "seller": ["This field is required."]
}
```

**Solution:**
- Ensure `subtotal` and `total` are included in request body
- `receipt_number` and `seller` are auto-populated - remove them from request body
- Make sure you're authenticated (Bearer token required)

### Issue: Authentication Error
**Error:**
```json
{
  "success": false,
  "status_code": 401,
  "error": {
    "code": "AUTHENTICATION_REQUIRED",
    "message": "Authentication credentials were not provided."
  }
}
```

**Solution:**
- Add Authorization header: `Bearer {your_access_token}`
- Ensure token hasn't expired (refresh if needed)

### Issue: Product Not Found
**Error:**
```json
{
    "items": [
        {"product": ["Invalid pk \"999\" - object does not exist."]}
    ]
}
```

**Solution:**
- Verify product ID exists: `GET /api/products/{id}/`
- Check if product is active: `is_active: true`

---

## Error Handling

## Error Handling

### Standard Error Response Format

All API errors follow a consistent format to make client-side error handling easier:

\`\`\`json
{
  "success": false,
  "status_code": 400,
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "Validation failed for one or more fields",
    "field_errors": {
      "email": ["This field is required."],
      "password": ["This field may not be blank."]
    }
  }
}
\`\`\`

### Error Response Structure

| Field | Type | Description |
|-------|------|-------------|
| `success` | boolean | Always `false` for errors |
| `status_code` | integer | HTTP status code |
| `error.code` | string | Error code for programmatic handling |
| `error.message` | string | Human-readable error message |
| `error.field_errors` | object | Field-specific validation errors (when applicable) |

### Common Error Codes and Status Codes

| Status | Code | Meaning | Example |
|--------|------|---------|---------|
| 400 | `VALIDATION_ERROR` | Request data validation failed | Invalid field values |
| 401 | `AUTHENTICATION_REQUIRED` | Missing or invalid authentication | No token provided |
| 403 | `PERMISSION_DENIED` | User lacks required permissions | Non-admin accessing admin endpoint |
| 404 | `NOT_FOUND` | Resource not found | Requested resource doesn't exist |
| 405 | `METHOD_NOT_ALLOWED` | HTTP method not allowed | Using POST on GET-only endpoint |
| 409 | `CONFLICT` | Resource conflict | Duplicate username/email |
| 429 | `RATE_LIMIT_EXCEEDED` | Too many requests | API rate limit exceeded |

---

#### Example Error Responses

#### 400 - Validation Error (Field Validation)
\`\`\`json
{
  "success": false,
  "status_code": 400,
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "Validation failed for one or more fields",
    "field_errors": {
      "email": ["Enter a valid email address."],
      "password": ["This field may not be blank."],
      "price": ["Ensure this value is greater than 0."]
    }
  }
}
\`\`\`

#### 400 - Validation Error (General)
\`\`\`json
{
  "success": false,
  "status_code": 400,
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "Cannot delete category with existing products"
  }
}
\`\`\`

#### 401 - Authentication Required
\`\`\`json
{
  "success": false,
  "status_code": 401,
  "error": {
    "code": "AUTHENTICATION_REQUIRED",
    "message": "Authentication credentials were not provided."
  }
}
\`\`\`

#### 401 - Invalid Credentials
\`\`\`json
{
  "success": false,
  "status_code": 401,
  "error": {
    "code": "AUTHENTICATION_REQUIRED",
    "message": "No active account found with the given credentials"
  }
}
\`\`\`

#### 401 - Token Expired
\`\`\`json
{
  "success": false,
  "status_code": 401,
  "error": {
    "code": "AUTHENTICATION_REQUIRED",
    "message": "Given token not valid for any token type"
  }
}
\`\`\`

#### 403 - Permission Denied
\`\`\`json
{
  "success": false,
  "status_code": 403,
  "error": {
    "code": "PERMISSION_DENIED",
    "message": "You do not have permission to perform this action."
  }
}
\`\`\`

#### 403 - Role-Based Access Denied
\`\`\`json
{
  "success": false,
  "status_code": 403,
  "error": {
    "code": "PERMISSION_DENIED",
    "message": "Only admins can create notifications"
  }
}
\`\`\`

#### 404 - Resource Not Found
\`\`\`json
{
  "success": false,
  "status_code": 404,
  "error": {
    "code": "NOT_FOUND",
    "message": "Not found."
  }
}
\`\`\`

#### 405 - Method Not Allowed
\`\`\`json
{
  "success": false,
  "status_code": 405,
  "error": {
    "code": "METHOD_NOT_ALLOWED",
    "message": "Method 'POST' not allowed."
  }
}
\`\`\`

#### 409 - Resource Conflict
\`\`\`json
{
  "success": false,
  "status_code": 409,
  "error": {
    "code": "CONFLICT",
    "message": "User with this email already exists."
  }
}
\`\`\`

#### 429 - Rate Limit Exceeded
\`\`\`json
{
  "success": false,
  "status_code": 429,
  "error": {
    "code": "RATE_LIMIT_EXCEEDED",
    "message": "Request was throttled. Expected available in 60 seconds"
  }
}
\`\`\`

---

## Common HTTP Status Codes

| Code | Meaning | Example |
|------|---------|---------|
| 200 | OK | Request successful |
| 201 | Created | Resource successfully created |
| 204 | No Content | Successful deletion |
| 400 | Bad Request | Invalid data in request |
| 401 | Unauthorized | Missing/invalid token |
| 403 | Forbidden | User doesn't have permission |
| 404 | Not Found | Resource not found |
| 500 | Server Error | Server error |

### Example Error Responses

**401 - Invalid Credentials:**
\`\`\`json
{
  "success": false,
  "status_code": 401,
  "error": {
    "code": "AUTHENTICATION_REQUIRED",
    "message": "No active account found with the given credentials"
  }
}
\`\`\`

**403 - Permission Denied:**
\`\`\`json
{
  "success": false,
  "status_code": 403,
  "error": {
    "code": "PERMISSION_DENIED",
    "message": "You do not have permission to perform this action."
  }
}
\`\`\`

**400 - Validation Error:**
\`\`\`json
{
  "success": false,
  "status_code": 400,
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "Validation failed for one or more fields",
    "field_errors": {
      "name": ["This field may not be blank."],
      "price": ["Ensure this value is greater than or equal to 0."]
    }
  }
}
\`\`\`

**404 - Not Found:**
\`\`\`json
{
  "success": false,
  "status_code": 404,
  "error": {
    "code": "NOT_FOUND",
    "message": "Not found."
  }
}
\`\`\`

---

## Client-Side Error Handling

### JavaScript/TypeScript Example

\`\`\`javascript
// Example function to handle API responses
async function handleApiResponse(response) {
  const data = await response.json();
  
  if (!response.ok) {
    // Handle different error types based on error code
    switch (data.error.code) {
      case 'AUTHENTICATION_REQUIRED':
        // Redirect to login or refresh token
        window.location.href = '/login';
        break;
        
      case 'PERMISSION_DENIED':
        // Show permission denied message
        showError('You do not have permission to perform this action');
        break;
        
      case 'VALIDATION_ERROR':
        // Handle field validation errors
        if (data.error.field_errors) {
          displayFieldErrors(data.error.field_errors);
        } else {
          showError(data.error.message);
        }
        break;
        
      case 'NOT_FOUND':
        // Handle resource not found
        showError('The requested resource was not found');
        break;
        
      default:
        // Handle other errors
        showError(data.error.message || 'An error occurred');
    }
    
    throw new Error(data.error.message);
  }
  
  return data;
}

// Example usage
try {
  const response = await fetch('/api/products/', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'Authorization': \`Bearer \${accessToken}\`
    },
    body: JSON.stringify(productData)
  });
  
  const result = await handleApiResponse(response);
  console.log('Success:', result);
  
} catch (error) {
  console.error('API Error:', error.message);
}
\`\`\`

### Python Example (using requests)

\`\`\`python
import requests

class APIError(Exception):
    pass

class AuthenticationError(APIError):
    pass

class ValidationError(APIError):
    def __init__(self, message, field_errors=None):
        super().__init__(message)
        self.field_errors = field_errors or {}

class NotFoundError(APIError):
    pass

def handle_api_response(response):
    """Handle API response and errors"""
    data = response.json()
    
    if not response.ok:
        error_code = data.get('error', {}).get('code', 'UNKNOWN_ERROR')
        error_message = data.get('error', {}).get('message', 'An error occurred')
        
        if error_code == 'AUTHENTICATION_REQUIRED':
            raise AuthenticationError(error_message)
        elif error_code == 'PERMISSION_DENIED':
            raise PermissionError(error_message)
        elif error_code == 'VALIDATION_ERROR':
            field_errors = data.get('error', {}).get('field_errors', {})
            raise ValidationError(error_message, field_errors)
        elif error_code == 'NOT_FOUND':
            raise NotFoundError(error_message)
        else:
            raise APIError(error_message)
    
    return data

# Example usage
try:
    response = requests.post(
        'http://localhost:8000/api/products/',
        json=product_data,
        headers={'Authorization': f'Bearer {access_token}'}
    )
    
    result = handle_api_response(response)
    print('Success:', result)
    
except AuthenticationError:
    # Handle authentication error - refresh token or redirect to login
    print('Authentication required')
except ValidationError as e:
    # Handle validation errors
    print('Validation errors:', e.field_errors)
except NotFoundError:
    # Handle not found
    print('Resource not found')
except Exception as e:
    print('Error:', str(e))
\`\`\`

### Error Handling Best Practices

1. **Always check the `success` field** - It's `false` for all errors
2. **Use the `error.code` field** - For programmatic error handling
3. **Display `error.message`** - Human-readable error messages for users
4. **Handle `field_errors`** - Show validation errors next to form fields
5. **Implement retry logic** - For transient errors (429, 500, 503)
6. **Log errors properly** - Include context for debugging
7. **Graceful degradation** - Handle network errors and timeouts
8. **User feedback** - Provide clear error messages to users

### Common Error Handling Patterns

#### Form Validation Errors
\`\`\`javascript
function displayFieldErrors(fieldErrors) {
  // Clear previous errors
  document.querySelectorAll('.error-message').forEach(el => el.remove());
  
  // Display new errors
  Object.keys(fieldErrors).forEach(field => {
    const fieldElement = document.querySelector(\`[name="\${field}"]\`);
    if (fieldElement) {
      const errorDiv = document.createElement('div');
      errorDiv.className = 'error-message text-red-500 text-sm mt-1';
      errorDiv.textContent = fieldErrors[field].join(', ');
      fieldElement.parentNode.appendChild(errorDiv);
    }
  });
}
\`\`\`

#### Token Refresh Logic
\`\`\`javascript
async function refreshAccessToken() {
  try {
    const response = await fetch('/api/auth/refresh/', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ refresh: localStorage.getItem('refreshToken') })
    });
    
    if (response.ok) {
      const data = await response.json();
      localStorage.setItem('accessToken', data.access);
      return data.access;
    } else {
      // Refresh token expired, redirect to login
      window.location.href = '/login';
    }
  } catch (error) {
    console.error('Token refresh failed:', error);
    window.location.href = '/login';
  }
}
\`\`\`

---

## Postman Environment Setup

### Setting Up Environment Variables

1. **Create new Environment**
   - Click "Environments" in Postman
   - Click "+" to create new environment
   - Name it "KitchenWare Development"

2. **Add Variables**

| Variable | Initial Value | Current Value |
|----------|---------------|---------------|
| base_url | http://localhost:8000 | http://localhost:8000 |
| access_token | (empty) | (empty) |
| refresh_token | (empty) | (empty) |
| admin_email | admin@kitchenware.co.tz | admin@kitchenware.co.tz |
| admin_password | YourSecurePassword123 | YourSecurePassword123 |
| seller_email | seller1@kitchenware.co.tz | seller1@kitchenware.co.tz |
| seller_password | YourSecurePassword123 | YourSecurePassword123 |

3. **Auto-Update Token (Pre-request Script)**

In the Login request, go to "Tests" tab and add:

\`\`\`javascript
if (pm.response.code === 200) {
    var jsonData = pm.response.json();
    pm.environment.set("access_token", jsonData.access);
    pm.environment.set("refresh_token", jsonData.refresh);
    console.log("Access token saved to environment");
}
\`\`\`

4. **Use Variables in Requests**

Authorization Header:
\`\`\`
Bearer {{access_token}}
\`\`\`

In request body:
\`\`\`json
{
  "email": "{{admin_email}}",
  "password": "{{admin_password}}"
}
\`\`\`

---

## 🆕 Admin Export Functionality

### Overview
The system provides comprehensive data export capabilities for administrators to extract business reports in CSV and JSON formats.

### Export Endpoints

#### 1. Sales Export
**Endpoint**: `GET /api/reports/exports/sales/`  
**Authentication**: Admin token required  
**Description**: Export complete sales data with customer and item details

**Parameters**:
- `format` (optional): `csv` or `json` (default: csv)
- `start_date` (optional): ISO format date (e.g., "2025-01-01")
- `end_date` (optional): ISO format date (e.g., "2025-12-31")

**CSV Export Example**:
```bash
curl -H "Authorization: Bearer YOUR_ADMIN_TOKEN" \
  "http://localhost:8000/api/reports/exports/sales/?format=csv&start_date=2025-01-01" \
  -o sales_report.csv
```

**JSON Export Example**:
```bash
curl -H "Authorization: Bearer YOUR_ADMIN_TOKEN" \
  "http://localhost:8000/api/reports/exports/sales/?format=json" \
  -o sales_report.json
```

**CSV Columns**:
- Receipt Number, Date, Seller, Customer, Customer Phone
- Subtotal, Tax, Discount, Total, Payment Method, Status  
- Items Count, Notes

**JSON Structure**:
```json
[
  {
    "receipt_number": "RCP-20251118-12345",
    "date": "2025-11-18T10:30:00+03:00",
    "seller": {
      "id": 2,
      "name": "John Doe", 
      "email": "seller1@kitchenware.co.tz"
    },
    "customer": {
      "name": "Mary Johnson",
      "phone": "+255734567890"
    },
    "subtotal": 210000.00,
    "tax": 36000.00,
    "discount": 10000.00,
    "total": 236000.00,
    "payment_method": "cash",
    "status": "completed",
    "notes": "First customer purchase",
    "items": [
      {
        "product_name": "Stainless Steel Cooking Pot 5L",
        "product_sku": "POT-001",
        "quantity": 1,
        "unit_price": 125000.00,
        "total_price": 125000.00,
        "discount": 0.00
      }
    ]
  }
]
```

#### 2. Products/Inventory Export
**Endpoint**: `GET /api/reports/exports/products/`  
**Authentication**: Admin token required  
**Description**: Export complete product inventory with stock status

**Parameters**:
- `format` (optional): `csv` or `json` (default: csv)

**Export Example**:
```bash
curl -H "Authorization: Bearer YOUR_ADMIN_TOKEN" \
  "http://localhost:8000/api/reports/exports/products/?format=csv" \
  -o products_inventory.csv
```

**CSV Columns**:
- SKU, Name, Category, Price, Cost Price, Stock, Min Stock
- Unit, Brand, Supplier, Material, Weight, Profit Margin  
- Stock Status, Inventory Value, Created Date

**JSON Structure**:
```json
[
  {
    "sku": "POT-001",
    "name": "Stainless Steel Cooking Pot 5L",
    "description": "Heavy-duty stainless steel pot for cooking",
    "category": {
      "id": 1,
      "name": "Cookware"
    },
    "price": 125000.00,
    "cost_price": 80000.00,
    "stock": 50,
    "min_stock": 10,
    "unit": "pcs",
    "brand": "Premium Cookware",
    "supplier": "Supplier A",
    "material": "Stainless Steel",
    "weight": 2.5,
    "profit_margin": 56.25,
    "stock_status": "in_stock",
    "inventory_value": 6250000.00,
    "created_at": "2025-11-18T01:40:55.775761+03:00",
    "is_active": true
  }
]
```

#### 3. Users Export  
**Endpoint**: `GET /api/reports/exports/users/`  
**Authentication**: Admin token required  
**Description**: Export user data with optional sales performance

**Parameters**:
- `format` (optional): `csv` or `json` (default: csv)
- `role` (optional): Filter by user role (`admin`, `seller`, `customer`)

**Export Examples**:
```bash
# Export all users
curl -H "Authorization: Bearer YOUR_ADMIN_TOKEN" \
  "http://localhost:8000/api/reports/exports/users/?format=csv" \
  -o all_users.csv

# Export only sellers
curl -H "Authorization: Bearer YOUR_ADMIN_TOKEN" \
  "http://localhost:8000/api/reports/exports/users/?format=json&role=seller" \
  -o sellers_performance.json
```

**CSV Columns**:
- ID, Username, Email, First Name, Last Name, Role
- Phone, Employee ID, Department, Salary, Commission Rate
- Is Active, Date Joined, Last Login

**JSON Structure** (includes sales performance for sellers):
```json
[
  {
    "id": 2,
    "username": "seller1",
    "email": "seller1@kitchenware.co.tz",
    "first_name": "John",
    "last_name": "Doe",
    "full_name": "John Doe",
    "role": "seller",
    "phone": "+255712345678",
    "address": "",
    "employee_id": "EMP001",
    "department": "Sales",
    "salary": 1500000.00,
    "commission_rate": 5.00,
    "is_active": true,
    "date_joined": "2025-11-18T01:40:55.765123+03:00",
    "last_login": null,
    "sales_performance": {
      "total_sales": 15,
      "total_revenue": 2500000.00,
      "average_sale": 166666.67
    }
  }
]
```

### Export Features

#### File Download Handling
All export endpoints return proper file download responses:
- **Content-Disposition**: `attachment; filename="report_YYYYMMDD_HHMM.ext"`
- **Content-Type**: `text/csv` or `application/json`
- **Timestamped Filenames**: Automatic timestamp in filename

#### Error Handling for Exports
```json
// Invalid format
{
  "success": false,
  "status_code": 400,
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "Unsupported format. Use csv or json."
  }
}

// Invalid date format
{
  "success": false,
  "status_code": 400,
  "error": {
    "code": "VALIDATION_ERROR", 
    "message": "Invalid start_date format. Use ISO format."
  }
}

// Insufficient permissions
{
  "success": false,
  "status_code": 403,
  "error": {
    "code": "PERMISSION_DENIED",
    "message": "You do not have permission to perform this action."
  }
}
```

### JavaScript/Frontend Integration

#### Download File from API Response
```javascript
async function downloadReport(endpoint, filename) {
  try {
    const response = await fetch(`/api/reports/exports/${endpoint}/`, {
      method: 'GET',
      headers: {
        'Authorization': `Bearer ${localStorage.getItem('access_token')}`,
        'Accept': 'text/csv'
      }
    });

    if (!response.ok) {
      throw new Error('Export failed');
    }

    const blob = await response.blob();
    const url = window.URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.style.display = 'none';
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    window.URL.revokeObjectURL(url);
  } catch (error) {
    console.error('Download failed:', error);
  }
}

// Usage examples
downloadReport('sales?format=csv&start_date=2025-01-01', 'sales_report.csv');
downloadReport('products?format=json', 'inventory.json');
downloadReport('users?format=csv&role=seller', 'sellers.csv');
```

#### React Example with Date Range
```jsx
import React, { useState } from 'react';

function ExportReports() {
  const [dateRange, setDateRange] = useState({
    start_date: '',
    end_date: ''
  });

  const exportSales = async (format) => {
    const params = new URLSearchParams({
      format: format,
      ...(dateRange.start_date && { start_date: dateRange.start_date }),
      ...(dateRange.end_date && { end_date: dateRange.end_date })
    });

    try {
      const response = await fetch(`/api/reports/exports/sales/?${params}`, {
        headers: {
          'Authorization': `Bearer ${localStorage.getItem('access_token')}`
        }
      });

      if (response.ok) {
        const blob = await response.blob();
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = `sales_report_${new Date().getTime()}.${format}`;
        a.click();
        URL.revokeObjectURL(url);
      }
    } catch (error) {
      console.error('Export failed:', error);
    }
  };

  return (
    <div>
      <h3>Export Reports</h3>
      <div>
        <input
          type="date"
          value={dateRange.start_date}
          onChange={(e) => setDateRange({...dateRange, start_date: e.target.value})}
          placeholder="Start Date"
        />
        <input
          type="date"
          value={dateRange.end_date}
          onChange={(e) => setDateRange({...dateRange, end_date: e.target.value})}
          placeholder="End Date"
        />
      </div>
      <div>
        <button onClick={() => exportSales('csv')}>Export Sales CSV</button>
        <button onClick={() => exportSales('json')}>Export Sales JSON</button>
      </div>
    </div>
  );
}
```

### Security Considerations

#### Access Control
- **Admin Only**: All export endpoints require admin role
- **Token Validation**: Valid JWT token required
- **Rate Limiting**: Consider implementing rate limiting for large exports

#### Data Privacy  
- **Sensitive Data**: Password hashes and sensitive fields excluded
- **Role-based Filtering**: Users can only export data they have permission to view
- **Audit Logging**: Consider logging export activities for compliance

### Performance Tips

#### Large Dataset Handling
```python
# For very large datasets, consider implementing streaming responses
from django.http import StreamingHttpResponse
import csv

def stream_csv_export(queryset):
    def generate():
        writer = csv.writer(...)
        writer.writerow(headers)
        for obj in queryset.iterator(chunk_size=1000):
            writer.writerow(data)
            yield ...
    
    response = StreamingHttpResponse(generate(), content_type='text/csv')
    return response
```

#### Optimization Recommendations
1. **Database Indexing**: Ensure proper indexes on frequently filtered fields
2. **Eager Loading**: Use `select_related()` and `prefetch_related()` for related data
3. **Chunked Processing**: Process large datasets in chunks
4. **Background Tasks**: Use Celery for very large exports
5. **Caching**: Cache frequently requested reports

---
