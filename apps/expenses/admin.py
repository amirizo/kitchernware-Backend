from django.contrib import admin
from .models import Expense, ExpenseCategory


@admin.register(Expense)
class ExpenseAdmin(admin.ModelAdmin):
    list_display = ['date', 'vendor', 'category', 'description', 'amount']
    list_filter = ['vendor', 'category', 'date']


@admin.register(ExpenseCategory)
class ExpenseCategoryAdmin(admin.ModelAdmin):
    list_display = ['name', 'vendor', 'created_at']
    list_filter = ['vendor']
