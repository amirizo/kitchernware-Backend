from django.contrib import admin
from .models import InventoryTransaction


@admin.register(InventoryTransaction)
class InventoryTransactionAdmin(admin.ModelAdmin):
    list_display = ['product', 'transaction_type', 'quantity', 'unit_price', 'total_amount', 'created_at']
    list_filter = ['transaction_type', 'created_at']
    search_fields = ['product__name', 'reference_number']
    readonly_fields = ['created_by', 'created_at']
