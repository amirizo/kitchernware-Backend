import uuid

from django.conf import settings
from django.db import models


class OnlinePayment(models.Model):
    """A shop paying us through Senjaro Pay, for its subscription or a WhatsApp pack."""
    MONTHLY, YEARLY, WHATSAPP = 'monthly', 'yearly', 'whatsapp'
    ITEMS = [(MONTHLY, 'One month'), (YEARLY, 'One year'), (WHATSAPP, 'WhatsApp pack')]
    MOBILE, CARD = 'mobile', 'card'
    METHODS = [(MOBILE, 'Mobile money'), (CARD, 'Card')]
    PENDING, PAID, FAILED, CANCELLED, EXPIRED = 'pending', 'paid', 'failed', 'cancelled', 'expired'
    STATUSES = [(s, s.capitalize()) for s in (PENDING, PAID, FAILED, CANCELLED, EXPIRED)]

    # Also the idempotency key: Senjaro never starts the same payment twice
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    vendor = models.ForeignKey('vendors.Vendor', on_delete=models.CASCADE, related_name='online_payments')
    started_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='+')
    item = models.CharField(max_length=8, choices=ITEMS)
    # What was offered when it was started, so a price change meanwhile doesn't matter
    title = models.CharField(max_length=100)
    amount = models.PositiveIntegerField()  # whole TZS
    # WhatsApp credits in it, alone or added to a subscription, and their part of the amount
    credits = models.PositiveIntegerField(default=0)
    credits_price = models.PositiveIntegerField(default=0)
    # The VAT inside the amount, at the rate of that day
    vat_percent = models.PositiveSmallIntegerField(default=0)
    vat = models.PositiveIntegerField(default=0)
    # The subscription time it bought, once paid
    subscription_payment = models.OneToOneField(
        'vendors.SubscriptionPayment', on_delete=models.SET_NULL, null=True, related_name='online_payment')
    method = models.CharField(max_length=6, choices=METHODS)
    phone = models.CharField(max_length=15)
    # Email and address given for a card, to fill in next time
    details = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=9, choices=STATUSES, default=PENDING)
    # Senjaro's id for it. Empty while it isn't known whether the request arrived
    reference = models.CharField(max_length=100, blank=True)
    checkout_url = models.URLField(max_length=1000, blank=True)
    # What was sent, kept only until the reference is known
    request = models.JSONField(null=True)
    error = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    checked_at = models.DateTimeField(null=True)
    paid_at = models.DateTimeField(null=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [models.Index(fields=['status', 'created_at'])]

    def __str__(self):
        return f'{self.vendor}: {self.title}, TZS {self.amount:,} ({self.status})'
