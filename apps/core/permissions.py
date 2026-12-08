from rest_framework import permissions


class IsAdminUser(permissions.BasePermission):
    """A shop administrator. Shop data is further limited to their own shop (see core.tenancy)."""
    def has_permission(self, request, view):
        return bool(
            request.user and request.user.is_authenticated
            and request.user.role == 'admin' and request.user.vendor_id
        )


class IsPlatformAdmin(permissions.BasePermission):
    """Runs the platform: creates, suspends and reviews shops. Has no shop of its own."""
    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and request.user.role == 'superadmin')


class IsSellerOrAdmin(permissions.BasePermission):
    """Custom permission to allow sellers to access their own data and admins to access all."""
    def has_permission(self, request, view):
        return request.user and request.user.is_authenticated

    def has_object_permission(self, request, view, obj):
        if request.user.role == 'admin':
            return True
        if hasattr(obj, 'seller'):
            return obj.seller == request.user
        return False


class IsOwnerOrAdmin(permissions.BasePermission):
    """Object-level permission to only allow owners of an object or admins to edit it."""
    def has_object_permission(self, request, view, obj):
        if request.user.role == 'admin':
            return True
        return obj.created_by == request.user
