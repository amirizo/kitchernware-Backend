from django.contrib import admin

from .models import Plan, SubscriptionPayment, Vendor

admin.site.register(Plan)
admin.site.register(SubscriptionPayment)


@admin.register(Vendor)
class VendorAdmin(admin.ModelAdmin):
    list_display = ['name', 'slug', 'email', 'phone', 'is_active', 'subscription', 'subscription_ends_on', 'created_at']
    list_filter = ['is_active']
    search_fields = ['name', 'slug', 'email', 'phone']
    prepopulated_fields = {'slug': ('name',)}
