from django.contrib import admin
from .models import Sale, SaleItem


class SaleItemInline(admin.TabularInline):
    model = SaleItem
    extra = 0


@admin.register(Sale)
class SaleAdmin(admin.ModelAdmin):
    list_display = ['receipt_number', 'vendor', 'seller', 'customer_name', 'total', 'status', 'created_at']
    list_filter = ['vendor', 'status', 'payment_method', 'created_at']
    search_fields = ['receipt_number', 'customer_name', 'seller__email']
    inlines = [SaleItemInline]
    fieldsets = (
        ('Sale Info', {'fields': ('vendor', 'receipt_number', 'seller', 'status')}),
        ('Customer', {'fields': ('customer_name', 'customer_phone')}),
        ('Amounts', {'fields': ('subtotal', 'tax', 'discount', 'total')}),
        ('Payment', {'fields': ('payment_method', 'cash_received', 'change_amount')}),
        ('Notes', {'fields': ('notes',)}),
    )
    readonly_fields = ['receipt_number', 'created_at', 'updated_at']
