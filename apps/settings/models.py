from django.db import models
from django.contrib.auth import get_user_model
from django.core.validators import MinValueValidator, MaxValueValidator
import json

User = get_user_model()


class SystemSettings(models.Model):
    """Settings for one shop"""
    vendor = models.ForeignKey('vendors.Vendor', on_delete=models.PROTECT, related_name='settings')
    SETTING_TYPES = (
        ('string', 'String'),
        ('integer', 'Integer'),
        ('float', 'Float'),
        ('boolean', 'Boolean'),
        ('json', 'JSON'),
    )
    
    key = models.CharField(max_length=100, help_text="Setting key identifier (unique within a shop)")
    value = models.TextField(help_text="Setting value (stored as string)")
    setting_type = models.CharField(max_length=10, choices=SETTING_TYPES, default='string')
    description = models.TextField(blank=True, help_text="Description of what this setting does")
    category = models.CharField(max_length=50, default='general', help_text="Setting category")
    is_public = models.BooleanField(default=False, help_text="Can be accessed by non-admin users")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    
    class Meta:
        ordering = ['category', 'key']
        indexes = [
            models.Index(fields=['key']),
            models.Index(fields=['category']),
            models.Index(fields=['is_public']),
        ]
        constraints = [
            models.UniqueConstraint(fields=['vendor', 'key'], name='unique_setting_key_per_vendor'),
        ]
    
    def __str__(self):
        return f"{self.category}.{self.key}"
    
    def get_value(self):
        """Return the properly typed value"""
        if self.setting_type == 'boolean':
            return self.value.lower() in ('true', '1', 'yes', 'on')
        elif self.setting_type == 'integer':
            try:
                return int(self.value)
            except ValueError:
                return 0
        elif self.setting_type == 'float':
            try:
                return float(self.value)
            except ValueError:
                return 0.0
        elif self.setting_type == 'json':
            try:
                return json.loads(self.value)
            except json.JSONDecodeError:
                return {}
        return self.value
    
    def set_value(self, value):
        """Set the value with proper type conversion"""
        if self.setting_type == 'json':
            self.value = json.dumps(value)
        else:
            self.value = str(value)


class UserPreferences(models.Model):
    """User-specific preferences and settings"""
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='preferences')
    
    # UI Preferences
    theme = models.CharField(max_length=20, choices=[
        ('light', 'Light'),
        ('dark', 'Dark'),
        ('auto', 'Auto')
    ], default='light')
    
    language = models.CharField(max_length=10, choices=[
        ('en', 'English'),
        ('es', 'Spanish'),
        ('fr', 'French'),
        ('sw', 'Swahili')
    ], default='en')
    
    timezone = models.CharField(max_length=50, default='UTC')
    date_format = models.CharField(max_length=20, choices=[
        ('MM/DD/YYYY', 'MM/DD/YYYY'),
        ('DD/MM/YYYY', 'DD/MM/YYYY'),
        ('YYYY-MM-DD', 'YYYY-MM-DD'),
    ], default='MM/DD/YYYY')
    
    time_format = models.CharField(max_length=10, choices=[
        ('12h', '12 Hour'),
        ('24h', '24 Hour'),
    ], default='12h')
    
    currency_format = models.CharField(max_length=10, choices=[
        ('TZS', 'TZS'),
        ('USD', 'USD'),
        ('EUR', 'EUR'),
    ], default='TZS')
    
    # Dashboard Preferences
    dashboard_layout = models.JSONField(default=dict, help_text="Dashboard widget layout")
    default_page_size = models.IntegerField(
        default=25, 
        validators=[MinValueValidator(10), MaxValueValidator(100)],
        help_text="Default number of items per page"
    )
    
    # Notification Preferences
    email_notifications = models.BooleanField(default=True)
    push_notifications = models.BooleanField(default=True)
    sms_notifications = models.BooleanField(default=False)
    low_stock_alerts = models.BooleanField(default=True)
    daily_summary = models.BooleanField(default=True)
    
    # Sales Preferences (for sellers)
    default_payment_method = models.CharField(max_length=20, choices=[
        ('cash', 'Cash'),
        ('card', 'Card'),
        ('mobile', 'Mobile Money'),
    ], default='cash')
    
    auto_print_receipt = models.BooleanField(default=False)
    show_customer_suggestions = models.BooleanField(default=True)
    
    # Security Preferences
    session_timeout = models.IntegerField(
        default=30, 
        validators=[MinValueValidator(5), MaxValueValidator(120)],
        help_text="Session timeout in minutes"
    )
    two_factor_enabled = models.BooleanField(default=False)
    login_notifications = models.BooleanField(default=True)
    
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        verbose_name = "User Preferences"
        verbose_name_plural = "User Preferences"
    
    def __str__(self):
        return f"Preferences for {self.user.get_full_name()}"


class PasswordHistory(models.Model):
    """Track password history for security"""
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='password_history')
    password_hash = models.CharField(max_length=128)
    created_at = models.DateTimeField(auto_now_add=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.TextField(blank=True)
    
    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['user', '-created_at']),
        ]
    
    def __str__(self):
        return f"Password change for {self.user.username} at {self.created_at}"


class UserSession(models.Model):
    """Track user sessions for security monitoring"""
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='user_sessions')
    session_key = models.CharField(max_length=40, unique=True)
    ip_address = models.GenericIPAddressField()
    user_agent = models.TextField()
    location = models.CharField(max_length=100, blank=True)
    device_type = models.CharField(max_length=50, blank=True)
    is_active = models.BooleanField(default=True)
    last_activity = models.DateTimeField(auto_now=True)
    created_at = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        ordering = ['-last_activity']
        indexes = [
            models.Index(fields=['user', '-last_activity']),
            models.Index(fields=['session_key']),
            models.Index(fields=['is_active']),
        ]
    
    def __str__(self):
        return f"{self.user.username} - {self.ip_address} ({self.device_type})"
