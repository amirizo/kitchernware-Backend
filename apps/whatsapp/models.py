from django.conf import settings
from django.db import models
from django.db.models import Q

OFF, DAILY, WEEKLY, MONTHLY = 'off', 'daily', 'weekly', 'monthly'
HOW_OFTEN = [(OFF, 'Off'), (DAILY, 'Every day'), (WEEKLY, 'Every week'), (MONTHLY, 'Every month')]


class Recipient(models.Model):
    """A phone that gets a shop's reports on WhatsApp, once its owner has typed the code sent to it."""
    ENGLISH, SWAHILI = 'en', 'sw'
    EVENING, MORNING = 'evening', 'morning'

    vendor = models.ForeignKey('vendors.Vendor', on_delete=models.CASCADE, related_name='whatsapp_recipients')
    name = models.CharField(max_length=60)
    # International format, digits only: 255712345678
    phone = models.CharField(max_length=15)
    language = models.CharField(max_length=2, choices=[(ENGLISH, 'English'), (SWAHILI, 'Swahili')], default=ENGLISH)
    sales = models.CharField(max_length=7, choices=HOW_OFTEN, default=DAILY)
    best_sellers = models.CharField(max_length=7, choices=HOW_OFTEN, default=WEEKLY)
    low_stock = models.CharField(max_length=7, choices=HOW_OFTEN, default=WEEKLY)
    # The evening of the last day a report covers, or the morning after it
    send_at = models.CharField(max_length=7, choices=[(EVENING, 'Evening'), (MORNING, 'Morning')], default=EVENING)
    # Kliqo's id for the code that was sent. The code itself is never here
    verification_id = models.CharField(max_length=80, blank=True)
    verified_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['id']
        constraints = [models.UniqueConstraint(fields=['vendor', 'phone'], name='one_whatsapp_phone_per_shop')]

    def __str__(self):
        return f'{self.name} ({self.vendor})'


class Message(models.Model):
    """One report to one phone. The row is made before sending, so a report is never sent twice."""
    SALES, BEST_SELLERS, LOW_STOCK, TEST = 'sales', 'best_sellers', 'low_stock', 'test'
    # accepted: Kliqo has it. The rest is what WhatsApp said afterwards
    SENDING, ACCEPTED, DELIVERED, FAILED = 'sending', 'accepted', 'delivered', 'failed'

    recipient = models.ForeignKey(Recipient, on_delete=models.CASCADE, related_name='messages')
    report = models.CharField(max_length=12, choices=[
        (SALES, 'Sales'), (BEST_SELLERS, 'Best sellers'), (LOW_STOCK, 'Low stock'), (TEST, 'Test')])
    # The last day the report covers
    day = models.DateField()
    status = models.CharField(max_length=9, default=SENDING, choices=[
        (SENDING, 'Sending'), (ACCEPTED, 'Accepted'), (DELIVERED, 'Delivered'), (FAILED, 'Failed')])
    # Credits it took from the shop; 0 when given back
    cost = models.PositiveSmallIntegerField(default=0)
    attempts = models.PositiveSmallIntegerField(default=0)
    kliqo_id = models.CharField(max_length=40, blank=True)
    error = models.CharField(max_length=60, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-id']
        constraints = [models.UniqueConstraint(
            fields=['recipient', 'report', 'day'], condition=~Q(report='test'), name='one_whatsapp_report_per_day')]


class Credit(models.Model):
    """Credits added to a shop (or taken back, when negative). What reports used is on each Message."""
    vendor = models.ForeignKey('vendors.Vendor', on_delete=models.CASCADE, related_name='whatsapp_credit_entries')
    credits = models.IntegerField()
    note = models.CharField(max_length=100, blank=True)
    # Empty when the shop bought them itself
    added_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-id']
