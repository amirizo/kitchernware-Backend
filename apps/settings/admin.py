from django.contrib import admin
from .models import SystemSettings, UserPreferences, PasswordHistory, UserSession


@admin.register(SystemSettings)
class SystemSettingsAdmin(admin.ModelAdmin):
    list_display = ['key', 'category', 'setting_type', 'is_public', 'updated_at', 'updated_by']
    list_filter = ['category', 'setting_type', 'is_public']
    search_fields = ['key', 'description']
    readonly_fields = ['created_at', 'updated_at']
    
    fieldsets = (
        (None, {
            'fields': ('key', 'value', 'setting_type', 'description')
        }),
        ('Categorization', {
            'fields': ('category', 'is_public')
        }),
        ('Metadata', {
            'fields': ('created_at', 'updated_at', 'updated_by'),
            'classes': ('collapse',)
        }),
    )


@admin.register(UserPreferences)
class UserPreferencesAdmin(admin.ModelAdmin):
    list_display = ['user', 'theme', 'language', 'timezone', 'currency_format', 'updated_at']
    list_filter = ['theme', 'language', 'currency_format', 'email_notifications']
    search_fields = ['user__username', 'user__email', 'user__first_name', 'user__last_name']
    readonly_fields = ['created_at', 'updated_at']
    
    fieldsets = (
        ('User', {
            'fields': ('user',)
        }),
        ('UI Preferences', {
            'fields': ('theme', 'language', 'timezone', 'date_format', 'time_format', 'currency_format')
        }),
        ('Dashboard', {
            'fields': ('dashboard_layout', 'default_page_size')
        }),
        ('Notifications', {
            'fields': ('email_notifications', 'push_notifications', 'sms_notifications', 
                      'low_stock_alerts', 'daily_summary')
        }),
        ('Sales Preferences', {
            'fields': ('default_payment_method', 'auto_print_receipt', 'show_customer_suggestions')
        }),
        ('Security', {
            'fields': ('session_timeout', 'two_factor_enabled', 'login_notifications')
        }),
        ('Metadata', {
            'fields': ('created_at', 'updated_at'),
            'classes': ('collapse',)
        }),
    )


@admin.register(PasswordHistory)
class PasswordHistoryAdmin(admin.ModelAdmin):
    list_display = ['user', 'created_at', 'ip_address']
    list_filter = ['created_at']
    search_fields = ['user__username', 'user__email', 'ip_address']
    readonly_fields = ['user', 'password_hash', 'created_at', 'ip_address', 'user_agent']
    
    def has_add_permission(self, request):
        return False
    
    def has_change_permission(self, request, obj=None):
        return False


@admin.register(UserSession)
class UserSessionAdmin(admin.ModelAdmin):
    list_display = ['user', 'ip_address', 'device_type', 'is_active', 'last_activity', 'created_at']
    list_filter = ['is_active', 'device_type', 'created_at']
    search_fields = ['user__username', 'user__email', 'ip_address', 'location']
    readonly_fields = ['user', 'session_key', 'ip_address', 'user_agent', 'location', 
                      'device_type', 'last_activity', 'created_at']
    
    def has_add_permission(self, request):
        return False
    
    actions = ['deactivate_sessions']
    
    def deactivate_sessions(self, request, queryset):
        updated = queryset.update(is_active=False)
        self.message_user(request, f'{updated} sessions deactivated.')
    deactivate_sessions.short_description = "Deactivate selected sessions"
