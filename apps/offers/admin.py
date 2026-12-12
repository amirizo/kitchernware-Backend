from django.contrib import admin

from .models import Offer


@admin.register(Offer)
class OfferAdmin(admin.ModelAdmin):
    list_display = ['product', 'vendor', 'label', 'status', 'starts_on', 'ends_on']
    list_filter = ['vendor', 'kind']
