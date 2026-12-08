from django.contrib import admin
from .models import Category


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ['name', 'vendor', 'parent', 'is_active', 'sort_order']
    list_filter = ['vendor', 'is_active']
    search_fields = ['name']
    ordering = ['sort_order', 'name']
