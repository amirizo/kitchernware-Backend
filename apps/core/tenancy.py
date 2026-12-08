"""
Multi-vendor data isolation.

Every shop-owned record carries a `vendor`. Views read and write through these helpers so a
shop's team only ever sees its own data. Platform admins (role "superadmin") have no vendor and
manage shops through /api/vendors/ instead of the shop endpoints.
"""
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied


def current_vendor(request):
    """The signed-in user's shop. Accounts without one (platform admins) cannot use shop endpoints."""
    vendor = getattr(request.user, 'vendor', None)
    if vendor is None:
        raise PermissionDenied('This account is not linked to a shop.')
    return vendor


class VendorScopedMixin:
    """
    For ViewSets: list/retrieve/update/delete only see the user's shop, and create stamps it.
    Set vendor_lookup for models that reach the vendor through a relation (e.g. 'product__vendor').
    """
    vendor_lookup = 'vendor'

    def get_queryset(self):
        return super().get_queryset().filter(**{self.vendor_lookup: current_vendor(self.request)})

    def perform_create(self, serializer):
        serializer.save(vendor=current_vendor(self.request))


def same_vendor(serializer, obj):
    """Validate that a related object picked by id belongs to the user's shop."""
    if obj is None:
        return obj
    request = serializer.context.get('request')
    vendor_id = getattr(getattr(request, 'user', None), 'vendor_id', None)
    if request is not None and obj.vendor_id != vendor_id:
        # Same wording as DRF's own "not found" so other shops' ids are not revealed
        raise serializers.ValidationError(f'Invalid pk "{obj.pk}" - object does not exist.')
    return obj
