from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import SAFE_METHODS
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import AuthenticationFailed

from apps.users.security import session_ended

from .subscription import ENDED, OPEN_PATHS, is_view_only


class VendorJWTAuthentication(JWTAuthentication):
    """
    JWT auth that also locks out every member of a suspended shop, even with a valid token, and
    lets a shop whose subscription has ended look but not change. Every endpoint signs people in
    through here, so no view has to check it.
    """

    def authenticate(self, request):
        signed_in = super().authenticate(request)
        if signed_in and request.method not in SAFE_METHODS and not request.path.startswith(OPEN_PATHS):
            vendor = signed_in[0].vendor
            if vendor and is_view_only(vendor):
                raise PermissionDenied(ENDED, code='subscription_ended')
        return signed_in

    def get_user(self, validated_token):
        user = super().get_user(validated_token)
        if user.vendor_id and not user.vendor.is_active:
            raise AuthenticationFailed('This shop has been suspended. Contact the platform administrator.', code='vendor_suspended')
        if session_ended(user, validated_token):
            raise AuthenticationFailed('Your password was changed. Sign in again.', code='session_ended')
        return user
