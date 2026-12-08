from django.urls import path
from .views import (
    dashboard_stats, sales_report, seller_performance, inventory_report,
    export_sales_report, export_products_report, export_users_report, profit_and_loss
)

urlpatterns = [
    # Dashboard and reports
    path('dashboard/', dashboard_stats, name='dashboard-stats'),
    path('sales/', sales_report, name='sales-report'),
    path('sellers/', seller_performance, name='seller-performance'),
    path('inventory/', inventory_report, name='inventory-report'),
    path('pnl/', profit_and_loss, name='profit-and-loss'),
    
    # Export endpoints
    path('exports/sales/', export_sales_report, name='export-sales'),
    path('exports/products/', export_products_report, name='export-products'),
    path('exports/users/', export_users_report, name='export-users'),
]
