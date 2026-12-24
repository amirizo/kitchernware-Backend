from datetime import timedelta

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone
from django.utils.text import slugify

from .exchange import current_rate, saved_rate


class Vendor(models.Model):
    """
    One shop on the platform. Every product, category, sale, expense and setting belongs to
    exactly one vendor, and a vendor's team only ever sees its own records.
    """
    FREE, TRIAL, PAID = 'free', 'trial', 'paid'

    name = models.CharField(max_length=150)
    slug = models.SlugField(max_length=80, unique=True)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=30, blank=True)
    address = models.TextField(blank=True)
    # Shown in the app's sidebar for everyone in the shop
    logo = models.ImageField(upload_to='shop-logos/', blank=True, null=True)
    # Biggest discount a seller may give on a sale, as a percentage. 0: only administrators give discounts.
    max_seller_discount = models.PositiveSmallIntegerField(default=0, validators=[MaxValueValidator(100)])
    # What the shop works in: screens, receipts, files. All records are kept in TZS whatever this says
    currency = models.CharField(
        max_length=3, choices=[('TZS', 'Tanzanian shilling'), ('USD', 'US dollar')], default='TZS')
    # See subscription.py. The end date is the last day covered; a free shop has none
    subscription = models.CharField(
        max_length=5, choices=[(FREE, 'Free'), (TRIAL, 'Trial'), (PAID, 'Paid')], default=TRIAL)
    subscription_ends_on = models.DateField(null=True, blank=True)
    # Emails to its administrators (see apps/notifications/alerts.py), and what the last ones were about
    alert_low_stock = models.BooleanField(default=True)
    alert_subscription = models.BooleanField(default=True)
    low_stock_sent = models.JSONField(default=list, blank=True, editable=False)
    subscription_alert_sent = models.CharField(max_length=30, blank=True, editable=False)
    # Pays for reports on WhatsApp (see apps/whatsapp/credits.py)
    whatsapp_credits = models.PositiveIntegerField(default=0, editable=False)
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
        if self._state.adding and self.subscription == self.TRIAL and self.subscription_ends_on is None:
            self.subscription_ends_on = timezone.localdate() + timedelta(days=Plan.current().trial_days)
        super().save(*args, **kwargs)


class Plan(models.Model):
    """The one plan every shop is on. A single row, edited by platform admins; prices are in TZS."""
    monthly_price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True, validators=[MinValueValidator(0)])
    yearly_price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True, validators=[MinValueValidator(0)])
    # The VAT inside every price shops pay us, WhatsApp packs too. Zanzibar's rate; 0 shows no VAT
    vat_percent = models.PositiveSmallIntegerField(default=15, validators=[MaxValueValidator(50)])
    # Changing this affects shops that open from then on
    trial_days = models.PositiveSmallIntegerField(default=14, validators=[MaxValueValidator(365)])
    # Days a shop keeps working after its trial or paid time ends
    grace_days = models.PositiveSmallIntegerField(default=5, validators=[MaxValueValidator(60)])

    @classmethod
    def current(cls):
        return cls.objects.filter(pk=1).first() or cls(pk=1)

    def __str__(self):
        return 'Subscription plan'


class SubscriptionPayment(models.Model):
    """Money received from a shop: paid online, or recorded by a platform admin."""
    MONTHLY, YEARLY = 'monthly', 'yearly'
    PERIODS = [(MONTHLY, 'One month'), (YEARLY, 'One year')]
    METHODS = [('cash', 'Cash'), ('mobile', 'Mobile money'), ('bank', 'Bank transfer'), ('card', 'Card')]

    vendor = models.ForeignKey(Vendor, on_delete=models.CASCADE, related_name='subscription_payments')
    period = models.CharField(max_length=7, choices=PERIODS)
    amount = models.DecimalField(max_digits=12, decimal_places=2, validators=[MinValueValidator(0)])
    method = models.CharField(max_length=10, choices=METHODS)
    reference = models.CharField(max_length=100, blank=True)
    # First and last day it covers
    starts_on = models.DateField()
    ends_on = models.DateField()
    # Where the shop stood before, to go back to if this was recorded by mistake
    previous_kind = models.CharField(max_length=5)
    previous_ends_on = models.DateField(null=True)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    cancelled_at = models.DateTimeField(null=True)

    class Meta:
        ordering = ['-created_at', '-id']

    def __str__(self):
        return f'{self.vendor}: {self.get_period_display()} from {self.starts_on}'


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
