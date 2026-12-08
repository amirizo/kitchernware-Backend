from django.contrib import admin

from .models import Purchase, PurchaseItem, Supplier, SupplierPayment


@admin.register(Supplier)
class SupplierAdmin(admin.ModelAdmin):
    list_display = ['name', 'vendor', 'phone', 'is_active']
    list_filter = ['vendor', 'is_active']
    search_fields = ['name', 'phone', 'email']


class PurchaseItemInline(admin.TabularInline):
    model = PurchaseItem
    extra = 0
    readonly_fields = ['product', 'quantity', 'unit_cost', 'total_cost']
    can_delete = False


class SupplierPaymentInline(admin.TabularInline):
    model = SupplierPayment
    extra = 0


@admin.register(Purchase)
class PurchaseAdmin(admin.ModelAdmin):
    list_display = ['__str__', 'vendor', 'supplier', 'purchase_date', 'total']
    list_filter = ['vendor', 'purchase_date']
    search_fields = ['invoice_number', 'supplier__name']
    readonly_fields = ['number', 'total']
    inlines = [PurchaseItemInline, SupplierPaymentInline]
