from django.urls import path
from .views import dashboard_stats, sales_report, seller_performance, inventory_report

urlpatterns = [
    path('dashboard/', dashboard_stats, name='dashboard-stats'),
    path('sales/', sales_report, name='sales-report'),
    path('sellers/', seller_performance, name='seller-performance'),
    path('inventory/', inventory_report, name='inventory-report'),
]
