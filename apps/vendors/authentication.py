from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import AuthenticationFailed


class VendorJWTAuthentication(JWTAuthentication):
    """JWT auth that also locks out every member of a suspended shop, even with a valid token."""

    def get_user(self, validated_token):
        user = super().get_user(validated_token)
        if user.vendor_id and not user.vendor.is_active:
            raise AuthenticationFailed('This shop has been suspended. Contact the platform administrator.', code='vendor_suspended')
        return user
