from django.db import IntegrityError, models, transaction
from django.contrib.auth import get_user_model
from django.utils import timezone
from django.core.exceptions import ValidationError
import random

User = get_user_model()


class Sale(models.Model):
    STATUS_CHOICES = (
        ('pending', 'Pending'),
        ('completed', 'Completed'),
        ('cancelled', 'Cancelled'),
        ('refunded', 'Refunded'),
    )

    PAYMENT_METHODS = (
        ('cash', 'Cash'),
    )

    CURRENCIES = (
        ('TZS', 'Tanzanian shilling'),
        ('USD', 'US dollar'),
    )

    vendor = models.ForeignKey('vendors.Vendor', on_delete=models.PROTECT, related_name='sales')
    seller = models.ForeignKey(User, on_delete=models.CASCADE, related_name='sales')
    customer_name = models.CharField(max_length=255, blank=True)
    customer_phone = models.CharField(max_length=20, blank=True)

    subtotal = models.DecimalField(max_digits=12, decimal_places=2)
    tax = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    discount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    total = models.DecimalField(max_digits=12, decimal_places=2)

    payment_method = models.CharField(max_length=10, choices=PAYMENT_METHODS, default='cash')
    cash_received = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    change_amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    # Every amount above is in TZS, whatever the customer paid with. These say what was handed over:
    # cash_tendered is in cash_currency, and cash_received is its value in TZS.
    cash_currency = models.CharField(max_length=3, choices=CURRENCIES, default='TZS')
    cash_tendered = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    # What the till counted a dollar as when the sale was made, so a later rate doesn't change old sales
    exchange_rate = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)

    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default='pending')
    # Unique within a shop (see Meta.constraints), not across the platform
    receipt_number = models.CharField(max_length=50)
    notes = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['seller', '-created_at']),
            models.Index(fields=['status']),
            models.Index(fields=['-created_at']),
            models.Index(fields=['receipt_number']),
            models.Index(fields=['vendor', 'status', '-created_at'], name='sales_vendor_status_idx'),
        ]
        constraints = [
            models.UniqueConstraint(fields=['vendor', 'receipt_number'], name='unique_receipt_per_vendor'),
        ]

    def clean(self):
        """Validate sale data"""
        if self.cash_received and self.cash_received < self.total:
            raise ValidationError("Cash received cannot be less than total amount")
        
        if self.payment_method != 'cash':
            raise ValidationError("Only cash payments are accepted")

    RECEIPT_ATTEMPTS = 5

    def _new_receipt_number(self):
        """A receipt number not yet used by this shop."""
        prefix = f"RCP-{timezone.now().strftime('%Y%m%d')}-"
        while True:
            number = f"{prefix}{random.randint(10000, 99999)}"
            if not Sale.objects.filter(vendor_id=self.vendor_id, receipt_number=number).exists():
                return number

    def save(self, *args, **kwargs):
        generated = not self.receipt_number
        if generated:
            self.receipt_number = self._new_receipt_number()

        # Ensure payment method is cash
        self.payment_method = 'cash'
        
        # Calculate change if cash received
        if self.cash_received and self.cash_received >= self.total:
            self.change_amount = self.cash_received - self.total
        
        self.clean()
        if not generated:
            super().save(*args, **kwargs)
            return

        # Two tills in the same shop can pick the same free number at the same moment; the
        # database constraint rejects the second one, so draw again. The savepoint keeps the
        # surrounding transaction (the rest of the sale) usable after a rejected insert.
        for attempt in range(self.RECEIPT_ATTEMPTS):
            try:
                with transaction.atomic():
                    super().save(*args, **kwargs)
                return
            except IntegrityError:
                if attempt == self.RECEIPT_ATTEMPTS - 1 or not Sale.objects.filter(
                    vendor_id=self.vendor_id, receipt_number=self.receipt_number
                ).exists():
                    raise  # out of attempts, or a different constraint failed
                self.receipt_number = self._new_receipt_number()

    def __str__(self):
        return f"Sale {self.receipt_number} - TZS {self.total:,.2f}"


class SaleItem(models.Model):
    sale = models.ForeignKey(Sale, related_name='items', on_delete=models.CASCADE)
    # PROTECT: deleting a sold product would rewrite past receipts and profit reports
    product = models.ForeignKey('products.Product', on_delete=models.PROTECT, related_name='sale_items')
    quantity = models.IntegerField()
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)
    total_price = models.DecimalField(max_digits=12, decimal_places=2)
    discount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    # The part of `discount` that came from the product's offer, and what the offer was called
    offer_discount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    offer_label = models.CharField(max_length=60, blank=True, default='')
    # The part of `discount` the cashier took off this product by hand (not the offer, not a share of
    # the whole-sale discount), so the sale's details can say which product was discounted
    line_discount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    # Cost price at the time of sale, so profit reports stay correct when cost prices change later
    unit_cost = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)

    class Meta:
        ordering = ['-sale__created_at']

    def clean(self):
        """Validate sale item data"""
        if self.quantity <= 0:
            raise ValidationError("Quantity must be greater than 0")
        
        if self.unit_price < 0:
            raise ValidationError("Unit price cannot be negative")
        
        if self.discount < 0:
            raise ValidationError("Discount cannot be negative")

    def save(self, *args, **kwargs):
        # Calculate total price
        self.total_price = (self.unit_price * self.quantity) - self.discount
        if self.unit_cost is None and self.product_id:
            self.unit_cost = self.product.cost_price
        
        # Validate data
        self.clean()
        
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.product.name} x {self.quantity} = TZS {self.total_price:,.2f}"
