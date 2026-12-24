from django.contrib import admin

from .models import OnlinePayment


@admin.register(OnlinePayment)
class OnlinePaymentAdmin(admin.ModelAdmin):
    """To look up a payment a shop asks about. Nothing is changed here: Senjaro decides what is paid."""
    list_display = ['created_at', 'vendor', 'title', 'amount', 'vat', 'method', 'phone', 'status', 'reference', 'error']
    list_filter = ['status', 'method', 'item']
    search_fields = ['reference', 'phone', 'vendor__name']
    exclude = ['request', 'details']

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
