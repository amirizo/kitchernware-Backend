from decimal import ROUND_DOWN, Decimal

from django.db import models
from django.utils import timezone


class Offer(models.Model):
    """
    A discount on one product that the till applies by itself, for every customer.
    A product has at most one offer. Sales keep their own copy of what was given
    (SaleItem.offer_label / offer_discount), so changing or deleting an offer never alters the past.
    """
    KINDS = (
        ('bxgy', 'Buy some, get some free'),
        ('percent', 'Percent off'),
        ('amount', 'Amount off each'),
    )

    vendor = models.ForeignKey('vendors.Vendor', on_delete=models.CASCADE, related_name='offers')
    product = models.OneToOneField('products.Product', on_delete=models.CASCADE, related_name='offer')
    # For the shop's own use, to tell offers apart. Empty only on offers from before names
    name = models.CharField(max_length=60, blank=True, default='')
    kind = models.CharField(max_length=10, choices=KINDS)
    # bxgy: "buy 2 get 1 free" is buy=2, get=1
    buy = models.PositiveSmallIntegerField(null=True, blank=True)
    get = models.PositiveSmallIntegerField(null=True, blank=True)
    # percent: 1-99. amount: shillings off each unit
    value = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    starts_on = models.DateField(default=timezone.localdate)
    ends_on = models.DateField(null=True, blank=True, help_text='Last day of the offer; empty = until removed')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at', '-id']

    def __str__(self):
        return f'{self.product}: {self.label}'

    @property
    def status(self):
        today = timezone.localdate()
        if self.starts_on > today:
            return 'scheduled'
        if self.ends_on and self.ends_on < today:
            return 'ended'
        return 'running'

    @property
    def label(self):
        if self.kind == 'bxgy':
            return f'Buy {self.buy} get {self.get} free'
        if self.kind == 'percent':
            return f'{self.value:.0f}% off'
        return f'TSh {self.value:,.0f} off each'

    def discount_for(self, unit_price, quantity):
        """What this offer takes off `quantity` units. lib/offers.ts in the app does the same sum."""
        if self.kind == 'bxgy':
            sets, rest = divmod(quantity, self.buy + self.get)
            free = sets * self.get + max(0, rest - self.buy)
            return unit_price * free
        if self.kind == 'percent':
            # Whole shillings
            return (unit_price * quantity * self.value / 100).quantize(Decimal('1'), rounding=ROUND_DOWN)
        return min(self.value, unit_price) * quantity


def running_offer(product):
    """The product's offer if it applies today, else None."""
    offer = getattr(product, 'offer', None)
    return offer if offer and offer.status == 'running' else None
