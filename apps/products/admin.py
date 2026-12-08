from django.contrib import admin
from .models import Product, ProductImage


class ProductImageInline(admin.TabularInline):
    model = ProductImage
    extra = 1


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    readonly_fields = ("barcode",)
    list_display = ['name', 'vendor', 'sku', 'category', 'price', 'stock', 'is_active']
    list_filter = ['vendor', 'is_active', 'category', 'created_at']
    search_fields = ['name', 'sku', 'brand']
    inlines = [ProductImageInline]
    fieldsets = (
        ('Product Info', {'fields': ('vendor', 'name', 'description', 'sku', 'barcode', 'category')}),
        ('Pricing', {'fields': ('price', 'cost_price')}),
        ('Stock', {'fields': ('stock', 'min_stock', 'max_stock', 'unit')}),
        ('Specifications', {'fields': ('weight', 'length', 'width', 'height', 'material', 'brand', 'supplier')}),
        ('Status', {'fields': ('is_active', 'created_by')}),
    )
