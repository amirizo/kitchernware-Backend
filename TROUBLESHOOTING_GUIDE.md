# KitchenWare Reports API - Troubleshooting Guide

## Issue Analysis
The 404 errors you're experiencing are likely due to one of these reasons:

### 1. Authentication Issues ✋
**Problem**: The APIs require admin authentication
**Status**: All endpoints return 401 (Unauthorized) without proper auth

**Solutions**:
```javascript
// Make sure your API client includes authentication
const headers = {
    'Authorization': 'Bearer YOUR_TOKEN_HERE',
    'Content-Type': 'application/json'
};

// Or for session authentication
const headers = {
    'X-CSRFToken': csrfToken,
    'Content-Type': 'application/json'
};
```

### 2. URL Configuration ✅
**Status**: All URLs are properly configured and working
- ✅ `/api/reports/dashboard/`
- ✅ `/api/reports/sales/`
- ✅ `/api/reports/sellers/`
- ✅ `/api/reports/inventory/`
- ✅ `/api/reports/exports/sales/`
- ✅ `/api/reports/exports/products/`
- ✅ `/api/reports/exports/users/`

### 3. Server Configuration ✅
**Status**: Django server is running correctly on 127.0.0.1:8000

## Quick Fix Steps

### Step 1: Verify Server is Running
```bash
python manage.py runserver 127.0.0.1:8000
```

### Step 2: Test Authentication
```bash
# Test with admin credentials
curl -X POST http://127.0.0.1:8000/api/auth/login/ \
  -H "Content-Type: application/json" \
  -d '{
    "username": "your_admin_username",
    "password": "your_admin_password"
  }'
```

### Step 3: Test Endpoint with Token
```bash
# Replace YOUR_TOKEN with actual token from login
curl -H "Authorization: Bearer YOUR_TOKEN" \
  http://127.0.0.1:8000/api/reports/dashboard/
```

### Step 4: Frontend API Service Fix
Update your API service to ensure proper authentication:

```typescript
// api-services.ts
class ReportsService {
  private getAuthHeaders() {
    const token = localStorage.getItem('auth_token');
    return {
      'Authorization': `Bearer ${token}`,
      'Content-Type': 'application/json'
    };
  }

  async exportSalesReport(params?: any): Promise<Blob> {
    const queryString = new URLSearchParams(params).toString();
    const url = `${this.baseUrl}/reports/sales/?format=csv&${queryString}`;
    
    const response = await fetch(url, {
      method: 'GET',
      headers: this.getAuthHeaders()
    });

    if (!response.ok) {
      throw new Error(`Export failed: ${response.status} ${response.statusText}`);
    }

    return response.blob();
  }

  async exportSellerPerformance(): Promise<Blob> {
    const response = await fetch(`${this.baseUrl}/reports/sellers/?format=csv`, {
      method: 'GET',
      headers: this.getAuthHeaders()
    });

    if (!response.ok) {
      throw new Error(`Export failed: ${response.status} ${response.statusText}`);
    }

    return response.blob();
  }

  async exportInventoryReport(): Promise<Blob> {
    const response = await fetch(`${this.baseUrl}/reports/inventory/?format=csv`, {
      method: 'GET',
      headers: this.getAuthHeaders()
    });

    if (!response.ok) {
      throw new Error(`Export failed: ${response.status} ${response.statusText}`);
    }

    return response.blob();
  }
}
```

## Test URLs Directly

### Working Test URLs:
1. **Dashboard**: http://127.0.0.1:8000/api/reports/dashboard/
2. **Sales Report**: http://127.0.0.1:8000/api/reports/sales/
3. **Sales CSV**: http://127.0.0.1:8000/api/reports/sales/?format=csv
4. **Seller Performance**: http://127.0.0.1:8000/api/reports/sellers/
5. **Seller CSV**: http://127.0.0.1:8000/api/reports/sellers/?format=csv
6. **Inventory Report**: http://127.0.0.1:8000/api/reports/inventory/
7. **Inventory CSV**: http://127.0.0.1:8000/api/reports/inventory/?format=csv

### Direct Export URLs:
1. **Export Sales**: http://127.0.0.1:8000/api/reports/exports/sales/
2. **Export Products**: http://127.0.0.1:8000/api/reports/exports/products/
3. **Export Users**: http://127.0.0.1:8000/api/reports/exports/users/

## Common Issues & Solutions

### Issue: "localhost:8000" vs "127.0.0.1:8000"
**Solution**: Use `127.0.0.1:8000` instead of `localhost:8000`

### Issue: CORS errors
**Solution**: Check Django CORS settings in development.py

### Issue: 401 Unauthorized
**Solution**: Verify admin user authentication and permissions

### Issue: 404 on CSV exports
**Solution**: Ensure proper authentication headers are included

### Issue: TypeError with decimal fields
**Solution**: ✅ FIXED - Commission rate calculations now properly handle Decimal types

## Admin User Creation
If you don't have an admin user:

```bash
python manage.py createsuperuser
```

Or programmatically:
```python
from apps.users.models import User
admin_user = User.objects.create_user(
    username='admin',
    email='admin@kitchenware.com',
    password='your_secure_password',
    role='admin',
    is_staff=True,
    is_superuser=True
)
```

## Frontend Integration Example

```typescript
// reports-section.tsx
const handleExport = async (reportType: string) => {
  try {
    let blob: Blob;
    
    switch (reportType) {
      case 'sales':
        blob = await reportsService.exportSalesReport();
        break;
      case 'sellers':
        blob = await reportsService.exportSellerPerformance();
        break;
      case 'inventory':
        blob = await reportsService.exportInventoryReport();
        break;
      default:
        throw new Error('Invalid report type');
    }

    // Download the file
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `${reportType}_report_${new Date().getTime()}.csv`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
    
  } catch (error) {
    console.error('Export error:', error);
    setError('Failed to generate export file');
  }
};
```

## Status Summary
- ✅ **URLs**: All properly configured
- ✅ **Views**: All functions working correctly
- ✅ **Decimal Fix**: TypeError resolved
- ✅ **CSV Export**: Only CSV format supported (JSON removed)
- ✅ **Server**: Running correctly
- ⚠️ **Authentication**: Requires proper admin token
- ⚠️ **Frontend**: May need authentication header fixes

## Next Steps
1. Verify admin authentication in your frontend
2. Check API service authentication headers
3. Test with Postman using proper Bearer tokens
4. Ensure you're using 127.0.0.1:8000 not localhost:8000
