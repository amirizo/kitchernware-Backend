from django.contrib import admin
from .models import User


@admin.register(User)
class UserAdmin(admin.ModelAdmin):
    list_display = ['email', 'username', 'vendor', 'role', 'first_name', 'last_name', 'date_joined']
    list_filter = ['vendor', 'role', 'is_active', 'date_joined']
    search_fields = ['email', 'username', 'first_name', 'last_name']
    fieldsets = (
        ('Account Info', {'fields': ('username', 'email', 'password')}),
        ('Personal Info', {'fields': ('first_name', 'last_name', 'phone', 'address', 'avatar')}),
        ('Role & Permissions', {'fields': ('vendor', 'role', 'is_active', 'is_staff', 'is_superuser')}),
        ('Seller Info', {'fields': ('employee_id', 'department', 'hire_date', 'salary', 'commission_rate', 'total_sales')}),
        ('System', {'fields': ('date_joined', 'last_login', 'last_login_ip')}),
    )
