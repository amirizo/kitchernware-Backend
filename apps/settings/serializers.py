from rest_framework import serializers
from django.contrib.auth import get_user_model, authenticate
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from .models import SystemSettings, UserPreferences, UserSession
import json

User = get_user_model()


class SystemSettingsSerializer(serializers.ModelSerializer):
    """Serializer for system settings"""
    value_typed = serializers.SerializerMethodField()
    
    class Meta:
        model = SystemSettings
        fields = ['id', 'key', 'value', 'value_typed', 'setting_type', 'description', 
                 'category', 'is_public', 'created_at', 'updated_at']
        read_only_fields = ['id', 'created_at', 'updated_at']
    
    def get_value_typed(self, obj):
        """Return the properly typed value"""
        return obj.get_value()
    
    def validate_value(self, value):
        """Validate value based on setting type"""
        setting_type = self.initial_data.get('setting_type', 'string')
        
        if setting_type == 'integer':
            try:
                int(value)
            except ValueError:
                raise serializers.ValidationError("Value must be a valid integer")
        elif setting_type == 'float':
            try:
                float(value)
            except ValueError:
                raise serializers.ValidationError("Value must be a valid number")
        elif setting_type == 'boolean':
            if value.lower() not in ('true', 'false', '1', '0', 'yes', 'no', 'on', 'off'):
                raise serializers.ValidationError("Value must be a valid boolean")
        elif setting_type == 'json':
            try:
                json.loads(value)
            except json.JSONDecodeError:
                raise serializers.ValidationError("Value must be valid JSON")
        
        return value


class UserPreferencesSerializer(serializers.ModelSerializer):
    """Serializer for user preferences"""
    
    class Meta:
        model = UserPreferences
        fields = [
            'theme', 'language', 'timezone', 'date_format', 'time_format', 
            'currency_format', 'dashboard_layout', 'default_page_size',
            'email_notifications', 'push_notifications', 'sms_notifications',
            'low_stock_alerts', 'daily_summary', 'default_payment_method',
            'auto_print_receipt', 'show_customer_suggestions', 'session_timeout',
            'two_factor_enabled', 'login_notifications', 'created_at', 'updated_at'
        ]
        read_only_fields = ['created_at', 'updated_at']
    
    def validate_dashboard_layout(self, value):
        """Validate dashboard layout JSON"""
        if not isinstance(value, dict):
            raise serializers.ValidationError("Dashboard layout must be a valid object")
        return value


class ChangePasswordSerializer(serializers.Serializer):
    """Serializer for changing password"""
    current_password = serializers.CharField(required=True)
    new_password = serializers.CharField(required=True)
    confirm_password = serializers.CharField(required=True)
    
    def validate_current_password(self, value):
        """Validate current password"""
        user = self.context['request'].user
        if not user.check_password(value):
            raise serializers.ValidationError("Current password is incorrect")
        return value
    
    def validate_new_password(self, value):
        """Validate new password"""
        user = self.context['request'].user
        try:
            validate_password(value, user)
        except ValidationError as e:
            raise serializers.ValidationError(list(e.messages))
        return value
    
    def validate(self, data):
        """Validate that passwords match and are different"""
        if data['new_password'] != data['confirm_password']:
            raise serializers.ValidationError("New passwords don't match")
        
        if data['current_password'] == data['new_password']:
            raise serializers.ValidationError("New password must be different from current password")
        
        return data


class ResetPasswordSerializer(serializers.Serializer):
    """Serializer for password reset (admin only)"""
    user_id = serializers.IntegerField(required=True)
    new_password = serializers.CharField(required=True)
    force_change = serializers.BooleanField(default=True)
    
    def validate_user_id(self, value):
        """Validate user exists"""
        try:
            User.objects.get(id=value)
        except User.DoesNotExist:
            raise serializers.ValidationError("User not found")
        return value
    
    def validate_new_password(self, value):
        """Validate new password"""
        try:
            # Get user if available for better validation
            user_id = self.initial_data.get('user_id')
            user = User.objects.get(id=user_id) if user_id else None
            validate_password(value, user)
        except User.DoesNotExist:
            validate_password(value)
        except ValidationError as e:
            raise serializers.ValidationError(list(e.messages))
        return value


class UserSessionSerializer(serializers.ModelSerializer):
    """Serializer for user sessions"""
    user_name = serializers.CharField(source='user.get_full_name', read_only=True)
    is_current = serializers.SerializerMethodField()
    
    class Meta:
        model = UserSession
        fields = ['id', 'user_name', 'ip_address', 'user_agent', 'location', 
                 'device_type', 'is_active', 'last_activity', 'created_at', 'is_current']
        read_only_fields = ['id', 'user_name', 'last_activity', 'created_at', 'is_current']
    
    def get_is_current(self, obj):
        """Check if this is the current session"""
        request = self.context.get('request')
        if request and hasattr(request, 'session'):
            return obj.session_key == request.session.session_key
        return False


class UpdateProfileSerializer(serializers.ModelSerializer):
    """Serializer for updating user profile"""
    
    class Meta:
        model = User
        fields = ['first_name', 'last_name', 'phone', 'address', 'avatar']
    
    def validate_phone(self, value):
        """Validate phone number format"""
        if value and not value.replace('+', '').replace('-', '').replace(' ', '').isdigit():
            raise serializers.ValidationError("Enter a valid phone number")
        return value
