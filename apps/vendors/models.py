from django.core.validators import MaxValueValidator
from django.db import models
from django.utils.text import slugify

from .exchange import current_rate, saved_rate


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
    # What the shop's screens show amounts in. All records are kept in TZS whatever this says
    currency = models.CharField(
        max_length=3, choices=[('TZS', 'Tanzanian shilling'), ('USD', 'US dollar')], default='TZS')
    # Suspended shops cannot sign in; their data is kept
    is_active = models.BooleanField(default=True)
    notes = models.TextField(blank=True, help_text='Internal notes, visible to platform admins only')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return self.name

    @property
    def usd_rate(self):
        """Today's TZS for one US dollar, the same for every shop; None if it was never found."""
        found = current_rate()
        return found.rate if found else None

    @property
    def usd_cash_rate(self):
        """What the till counts a dollar note as: the buying rate, a little under usd_rate."""
        found = saved_rate()
        return found.buying if found else None

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = unique_slug(self.name)
        super().save(*args, **kwargs)


class ExchangeRate(models.Model):
    """The latest TZS price of a foreign currency. Kept up to date by exchange.refresh()."""
    currency = models.CharField(max_length=3, unique=True)
    # The middle rate, and what a bank pays for the currency in cash
    rate = models.DecimalField(max_digits=10, decimal_places=2, null=True)
    buying = models.DecimalField(max_digits=10, decimal_places=2, null=True)
    # A key of exchange.SOURCES
    source = models.CharField(max_length=30, blank=True)
    # When the source published it
    published_at = models.DateTimeField(null=True)
    next_check = models.DateTimeField(null=True)

    def __str__(self):
        return f'1 {self.currency} = TZS {self.rate}'


def unique_slug(name):
    base = slugify(name)[:70] or 'shop'
    slug, n = base, 1
    while Vendor.objects.filter(slug=slug).exists():
        n += 1
        slug = f'{base}-{n}'
    return slug
