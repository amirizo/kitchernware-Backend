from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
from rest_framework import serializers
from rest_framework.exceptions import AuthenticationFailed
from django.contrib.auth import get_user_model

User = get_user_model()


def vendor_summary(user):
    v = user.vendor
    if not v:
        return None
    rate, cash_rate = v.usd_rate, v.usd_cash_rate
    return {
        'id': v.id, 'name': v.name, 'slug': v.slug,
        'logo': v.logo.url if v.logo else None,
        'currency': v.currency,
        'usd_rate': str(rate) if rate else None,
        'usd_cash_rate': str(cash_rate) if cash_rate else None,
    }


def user_payload(user):
    """The signed-in user as the app expects it after login or sign-up."""
    return {
        'id': user.id,
        'email': user.email,
        'name': user.get_full_name(),
        'role': user.role,
        'avatar': user.avatar.url if user.avatar else None,
        'vendor': vendor_summary(user),
    }


class CustomTokenObtainPairSerializer(TokenObtainPairSerializer):
    @classmethod
    def get_token(cls, user):
        token = super().get_token(user)
        token['role'] = user.role
        token['name'] = user.get_full_name()
        token['avatar'] = user.avatar.url if user.avatar else None
        token['vendor_id'] = user.vendor_id
        return token

    def validate(self, attrs):
        data = super().validate(attrs)
        if self.user.vendor_id and not self.user.vendor.is_active:
            raise AuthenticationFailed('This shop has been suspended. Contact the platform administrator.', code='vendor_suspended')
        if self.user.role != 'superadmin' and not self.user.vendor_id:
            raise AuthenticationFailed('This account is not linked to a shop.', code='no_vendor')
        data['user'] = user_payload(self.user)
        return data


class ChangePasswordSerializer(serializers.Serializer):
    old_password = serializers.CharField(write_only=True, required=True)
    new_password = serializers.CharField(write_only=True, required=True)
