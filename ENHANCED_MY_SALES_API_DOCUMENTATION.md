# Enhanced My Sales API Documentation

## Overview
The enhanced `/api/sales/my_sales/` endpoint provides comprehensive sales analytics and filtering capabilities for sellers to manage and analyze their sales data.

## 🚀 Enhanced Features Implemented

### ✅ **Period-Based Filtering**
```bash
# Daily Period (Today)
GET /api/sales/my_sales/?period=daily

# Daily Period (Specific Date)
GET /api/sales/my_sales/?period=daily&start_date=2025-11-18&end_date=2025-11-18

# Weekly Period (Current Week)
GET /api/sales/my_sales/?period=weekly

# Monthly Period (Current Month)
GET /api/sales/my_sales/?period=monthly

# Yearly Period (Current Year)
GET /api/sales/my_sales/?period=yearly

# Custom Date Range
GET /api/sales/my_sales/?start_date=2025-11-01&end_date=2025-11-30
```

### ✅ **Search Functionality**
```bash
# Search by Customer Name
GET /api/sales/my_sales/?search=John

# Search by Receipt Number
GET /api/sales/my_sales/?search=RCP-20251118

# Search by Phone Number
GET /api/sales/my_sales/?search=+255

# Search by Notes
GET /api/sales/my_sales/?search=urgent
```

### ✅ **Status Filtering**
```bash
# Completed Sales Only
GET /api/sales/my_sales/?status=completed

# Pending Sales Only  
GET /api/sales/my_sales/?status=pending

# Cancelled Sales Only
GET /api/sales/my_sales/?status=cancelled
```

### ✅ **Combined Filtering**
```bash
# Daily completed sales with search for specific date
GET /api/sales/my_sales/?period=daily&start_date=2025-11-18&end_date=2025-11-18&status=completed&search=Customer

# Weekly pending sales
GET /api/sales/my_sales/?period=weekly&status=pending

# Custom date range with specific customer search
GET /api/sales/my_sales/?start_date=2025-11-01&end_date=2025-11-30&search=John&status=completed
```

### ✅ **Pagination Support**
```bash
# Paginated results
GET /api/sales/my_sales/?page=1&page_size=10

# Pagination with filters
GET /api/sales/my_sales/?period=monthly&page=2&page_size=5
```

## 📊 Comprehensive Analytics Response

### Response Structure
```json
{
  "count": 25,
  "next": "http://localhost:8000/api/sales/my_sales/?page=2",
  "previous": null,
  "results": [
    {
      "id": 1,
      "receipt_number": "RCP-20251118-12345",
      "seller": 1,
      "seller_name": "John Seller",
      "customer_name": "Jane Customer",
      "subtotal": "100.00",
      "tax": "0.00",
      "discount": "0.00",
      "total": "100.00",
      "payment_method": "cash",
      "status": "completed",
      "created_at": "2025-11-18T10:30:00Z"
    }
    // ... more sales
  ],
  "analytics": {
    "period_info": {
      "period": "daily",
      "start_date": "2025-11-18",
      "end_date": "2025-11-18",
      "search_query": "",
      "status_filter": null
    },
    "statistics": {
      "total_sales": 15,
      "total_revenue": 2500.00,
      "average_sale_value": 166.67,
      "growth_rate": 12.5,
      "pending_sales": 3,
      "cancelled_sales": 1,
      "avg_items_per_sale": 2.4
    },
    "payment_methods_overview": [
      {
        "method": "cash",
        "count": 15,
        "total_amount": 2500.00,
        "percentage": 100.0
      }
    ],
    "top_selling_days": [
      {
        "date": "2025-11-18",
        "sales_count": 8,
        "revenue": 1200.00
      },
      {
        "date": "2025-11-17",
        "sales_count": 5,
        "revenue": 800.00
      }
      // ... more days
    ]
  }
}
```

## 📈 Analytics Details

### **Period Info**
- `period`: Filter type applied (daily, weekly, monthly, yearly, custom)
- `start_date`: Start date of the filtered period
- `end_date`: End date of the filtered period
- `search_query`: Search term applied
- `status_filter`: Status filter applied

### **Statistics**
- `total_sales`: Number of completed sales
- `total_revenue`: Total revenue from completed sales
- `average_sale_value`: Average value per sale
- `growth_rate`: Growth percentage compared to previous period
- `pending_sales`: Number of pending sales
- `cancelled_sales`: Number of cancelled sales
- `avg_items_per_sale`: Average number of items per sale

### **Payment Methods Overview**
- `method`: Payment method (currently only "cash")
- `count`: Number of sales using this method
- `total_amount`: Total amount for this payment method
- `percentage`: Percentage of total sales using this method

### **Top Selling Days**
- `date`: Date of sales
- `sales_count`: Number of sales on that day
- `revenue`: Total revenue for that day

## 🔧 Implementation Features

### **Intelligent Period Calculation**
- **Daily**: Automatically uses today if no dates provided
- **Weekly**: Calculates current week (Monday-Sunday)
- **Monthly**: Calculates current month (1st to last day)
- **Yearly**: Calculates current year (Jan 1 - Dec 31)
- **Custom**: Uses provided start_date and end_date

### **Growth Rate Calculation**
- Compares current period with previous period of same length
- Returns percentage change in revenue
- Handles edge cases (no previous data, zero division)

### **Robust Search**
- Searches across multiple fields: receipt_number, customer_name, customer_phone, notes
- Case-insensitive search
- Partial matching support

### **Performance Optimizations**
- Uses Django ORM select_related and prefetch_related
- Efficient database queries for analytics
- Proper indexing support

## 🛡️ Security & Permissions

### **Authentication**
- Requires JWT authentication
- Users can only see their own sales
- No admin access to other users' sales through this endpoint

### **Input Validation**
- Date format validation (YYYY-MM-DD)
- Invalid dates handled gracefully
- Status values validated against allowed choices

## 📝 Usage Examples

### **Scenario 1: Daily Sales Report**
Get today's sales with comprehensive analytics:
```bash
GET /api/sales/my_sales/?period=daily
```

### **Scenario 2: Specific Date Analysis**
Get sales for November 18, 2025 as requested:
```bash
GET /api/sales/my_sales/?period=daily&start_date=2025-11-18&end_date=2025-11-18
```

### **Scenario 3: Customer Search**
Find all sales for a specific customer:
```bash
GET /api/sales/my_sales/?search=John+Doe
```

### **Scenario 4: Monthly Performance**
Get current month's completed sales:
```bash
GET /api/sales/my_sales/?period=monthly&status=completed
```

### **Scenario 5: Growth Analysis**
Analyze last 30 days performance:
```bash
GET /api/sales/my_sales/?start_date=2025-10-19&end_date=2025-11-18
```

## 🧪 Testing

### **Test Data Created**
- ✅ 5 completed sales across different dates
- ✅ 1 pending sale
- ✅ 1 cancelled sale
- ✅ Multiple products and categories
- ✅ Comprehensive test scenarios

### **Test Coverage**
- ✅ All period types (daily, weekly, monthly, yearly, custom)
- ✅ Search functionality across all fields
- ✅ Status filtering for all statuses
- ✅ Combined filtering scenarios
- ✅ Pagination with analytics
- ✅ Error handling for invalid inputs
- ✅ Authentication requirements

## 📁 Files Modified/Created

1. **Enhanced Endpoint**: `apps/sales/views.py` - `my_sales` action
2. **Test Script**: `test_enhanced_my_sales.py`
3. **Postman Collection**: `Enhanced-My-Sales-API.postman_collection.json`
4. **Documentation**: This file

## 🚦 Ready for Production

The enhanced `/api/sales/my_sales/` endpoint is now production-ready with:

- ✅ Comprehensive analytics and filtering
- ✅ Robust error handling
- ✅ Security and authentication
- ✅ Performance optimizations
- ✅ Extensive testing coverage
- ✅ Complete documentation
- ✅ Postman collection for testing

The endpoint now fully supports all requested features:
- **Period**: Daily, weekly, monthly, yearly, custom
- **Date Filtering**: Start Date/End Date (18/11/2025 format supported)
- **Search**: Across receipt, customer, phone, notes
- **Analytics**: Total Sales, Average Sale, Growth Rate, Payment Methods Overview
- **Pagination**: Full pagination support with analytics preserved

## 🔗 Integration

Use the enhanced endpoint in your frontend to display:
1. **Dashboard**: Daily/weekly/monthly sales summaries
2. **Analytics**: Growth trends and performance metrics  
3. **Search**: Quick customer and receipt lookup
4. **Reports**: Filtered sales data with comprehensive statistics

The endpoint maintains backward compatibility while adding powerful new analytics and filtering capabilities.
