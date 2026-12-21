from django.core.validators import MaxValueValidator
from django.db import models
from django.utils.text import slugify


class Vendor(models.Model):
    """
    One shop on the platform. Every product, category, sale, expense and setting belongs to
    exactly one vendor, and a vendor's team only ever sees its own records.
    """
    name = models.CharField(max_length=150)
    slug = models.SlugField(max_length=80, unique=True)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=30, blank=True)
    address = models.TextField(blank=True)
    # Shown in the app's sidebar for everyone in the shop
    logo = models.ImageField(upload_to='shop-logos/', blank=True, null=True)
    # Biggest discount a seller may give on a sale, as a percentage. 0: only administrators give discounts.
    max_seller_discount = models.PositiveSmallIntegerField(default=0, validators=[MaxValueValidator(100)])
    # Suspended shops cannot sign in; their data is kept
    is_active = models.BooleanField(default=True)
    notes = models.TextField(blank=True, help_text='Internal notes, visible to platform admins only')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = unique_slug(self.name)
        super().save(*args, **kwargs)


def unique_slug(name):
    base = slugify(name)[:70] or 'shop'
    slug, n = base, 1
    while Vendor.objects.filter(slug=slug).exists():
        n += 1
        slug = f'{base}-{n}'
    return slug
