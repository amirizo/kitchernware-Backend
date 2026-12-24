from rest_framework_simplejwt.serializers import TokenObtainPairSerializer, TokenRefreshSerializer
from rest_framework import serializers
from rest_framework.exceptions import AuthenticationFailed
from django.contrib.auth import get_user_model
from django.contrib.auth.models import update_last_login

from apps.users.security import session_ended
from apps.vendors.subscription import state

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
        'subscription': state(v),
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
        # Only the email and password check; what to answer depends on two-factor
        super(TokenObtainPairSerializer, self).validate(attrs)
        check_may_sign_in(self.user)
        return {'user': self.user}


def check_may_sign_in(user):
    if user.vendor_id and not user.vendor.is_active:
        raise AuthenticationFailed('This shop has been suspended. Contact the platform administrator.', code='vendor_suspended')
    if user.role != 'superadmin' and not user.vendor_id:
        raise AuthenticationFailed('This account is not linked to a shop.', code='no_vendor')


def start_session(user):
    """Sign the user in: their tokens, and who they are."""
    refresh = CustomTokenObtainPairSerializer.get_token(user)
    update_last_login(None, user)
    return {'refresh': str(refresh), 'access': str(refresh.access_token), 'user': user_payload(user)}


class SessionRefreshSerializer(TokenRefreshSerializer):
    def validate(self, attrs):
        token = self.token_class(attrs['refresh'])
        user = User.objects.filter(pk=token.get('user_id'), is_active=True).first()
        if not user or session_ended(user, token):
            raise AuthenticationFailed('Sign in again.', code='session_ended')
        return super().validate(attrs)


class ChangePasswordSerializer(serializers.Serializer):
    old_password = serializers.CharField(write_only=True, required=True)
    new_password = serializers.CharField(write_only=True, required=True)
