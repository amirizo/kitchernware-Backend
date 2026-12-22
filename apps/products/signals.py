"""Clear a shop's cached product lists whenever something they show changes."""
from django.db import transaction
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from apps.categories.models import Category
from apps.offers.models import Offer
from apps.purchases.models import Supplier

from .cache import invalidate
from .models import Product, ProductImage


def _later(vendor_id):
    # Now, and again once the transaction commits: a list read while the change was still
    # uncommitted saw the old data, and the second clear keeps that from being served
    invalidate(vendor_id)
    transaction.on_commit(lambda: invalidate(vendor_id))


@receiver([post_save, post_delete], sender=Product)
def product_changed(sender, instance, **kwargs):
    # Includes stock going down after a sale and up after a purchase
    _later(instance.vendor_id)


@receiver([post_save, post_delete], sender=ProductImage)
def image_changed(sender, instance, **kwargs):
    vendor_id = Product.objects.filter(pk=instance.product_id).values_list('vendor_id', flat=True).first()
    _later(vendor_id)


@receiver([post_save, post_delete], sender=Offer)
def offer_changed(sender, instance, **kwargs):
    _later(instance.vendor_id)


@receiver([post_save, post_delete], sender=Category)
def category_changed(sender, instance, **kwargs):
    _later(instance.vendor_id)


@receiver([post_save, post_delete], sender=Supplier)
def supplier_changed(sender, instance, **kwargs):
    # Lists show the product's supplier by name; deleting one also unlinks its products
    _later(instance.vendor_id)
