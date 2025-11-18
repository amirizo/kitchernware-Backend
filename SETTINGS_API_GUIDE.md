# KitchenWare Settings API Guide

## Overview
The KitchenWare Settings API provides comprehensive endpoints for managing user profiles, preferences, passwords, system settings, and sessions. All endpoints require JWT authentication.

## Getting Started

### 1. Authentication Setup
First, obtain a JWT token by logging in:
```bash
POST /api/authentication/login/
{
    "username": "your_username",
    "password": "your_password"
}
```

Use the returned token in all subsequent requests:
```bash
Authorization: Bearer your_jwt_token_here
```

### 2. Running the Django Server
```bash
cd /Users/macbookair/Desktop/KitchenWare
python manage.py runserver
```

## API Endpoints Reference

### User Profile Management

#### Get User Profile
```bash
GET /api/settings/profile/
```
Returns user profile with basic info and preferences.

#### Update User Profile
```bash
PATCH /api/settings/profile/update/
{
    "first_name": "John",
    "last_name": "Doe", 
    "phone": "+255123456789",
    "address": "Dar es Salaam, Tanzania"
}
```

### User Preferences

#### Get User Preferences
```bash
GET /api/settings/preferences/
```

#### Update User Preferences
```bash
PATCH /api/settings/preferences/
{
    "theme": "dark",
    "language": "sw", 
    "email_notifications": false,
    "default_payment_method": "card",
    "session_timeout": 60,
    "currency_format": "USD"
}
```

**Available Options:**
- **theme**: "light", "dark", "auto"
- **language**: "en", "sw" 
- **default_payment_method**: "cash", "card", "mobile_money"
- **currency_format**: "USD", "TSH", "EUR", "GBP"

### Password Management

#### Change Password
```bash
POST /api/settings/change-password/
{
    "current_password": "currentPassword123",
    "new_password": "newSecurePassword456", 
    "confirm_password": "newSecurePassword456"
}
```

#### Reset User Password (Admin Only)
```bash
POST /api/settings/reset-password/
{
    "user_id": 2,
    "new_password": "temporaryPassword123",
    "force_change": true
}
```

### System Settings

#### Get System Settings
```bash
# All settings (Admin only)
GET /api/settings/system/

# Public settings only
GET /api/settings/system/?public_only=true

# By category
GET /api/settings/system/?category=general
```

#### Update System Setting (Admin Only)
```bash
POST /api/settings/system/update/
{
    "key": "app_version",
    "value": "1.0.0",
    "setting_type": "string",
    "description": "Application version",
    "category": "general",
    "is_public": true
}
```

**Setting Types:**
- "string", "integer", "float", "boolean", "json"

**Categories:**
- "general", "security", "notifications", "payments", "reports"

### Session Management

#### Get User Sessions
```bash
# Current user sessions
GET /api/settings/sessions/

# Specific user sessions (Admin only)
GET /api/settings/sessions/?user_id=2
```

#### Terminate Session
```bash
POST /api/settings/sessions/terminate/
{
    "session_id": 1
}
```

### Application Information

#### Get Application Info
```bash
GET /api/settings/app-info/
```

#### Get Security Overview
```bash
GET /api/settings/security/
```

## Error Handling

### Common Error Responses

#### 401 Unauthorized
```json
{
    "detail": "Authentication credentials were not provided."
}
```

#### 403 Forbidden
```json
{
    "detail": "You do not have permission to perform this action."
}
```

#### 400 Bad Request
```json
{
    "error": "Passwords do not match"
}
```

#### 404 Not Found
```json
{
    "detail": "User not found"
}
```

## Testing with Postman

1. **Import the Collection**: Import `KitchenWare-Settings-API.postman_collection.json`
2. **Set Variables**:
   - `base_url`: `http://127.0.0.1:8000`
   - `auth_token`: Your JWT token from login
3. **Authentication**: The collection is pre-configured to use Bearer token authentication

## Testing with cURL

### Get Authentication Token
```bash
curl -X POST http://127.0.0.1:8000/api/authentication/login/ \
  -H "Content-Type: application/json" \
  -d '{"username": "admin", "password": "admin123"}'
```

### Use Token in Requests
```bash
curl -X GET http://127.0.0.1:8000/api/settings/profile/ \
  -H "Authorization: Bearer YOUR_TOKEN_HERE" \
  -H "Content-Type: application/json"
```

## Database Migrations

If you haven't run migrations yet:
```bash
python manage.py makemigrations settings
python manage.py migrate
```

## Admin Interface

Access the admin interface to manage system settings:
```bash
http://127.0.0.1:8000/admin/settings/
```

## Security Features

- **Password History**: Tracks last 5 passwords to prevent reuse
- **Session Management**: Track and manage user sessions
- **Permission Controls**: Admin-only endpoints for sensitive operations
- **Data Validation**: Comprehensive validation for all inputs
- **Activity Tracking**: Audit trail for password changes and settings updates

## Next Steps

1. **Frontend Integration**: Use these endpoints in your frontend application
2. **API Documentation**: Full API docs available in `SETTINGS_API_DOCUMENTATION.json`
3. **Testing**: Use the provided test script and Postman collection
4. **Customization**: Extend models and endpoints based on your specific needs

## Support

For questions or issues with the Settings API, check:
1. Django server logs
2. API documentation files
3. Test scripts for example usage
