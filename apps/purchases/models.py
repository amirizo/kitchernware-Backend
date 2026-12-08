"""
Buying stock from suppliers.

A Purchase records one delivery: who it came from, what came in and at what cost. Saving it
adds the items to stock (see services.receive). What the shop still owes is the purchase total
minus the SupplierPayments recorded against it.
"""
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models.functions import Lower


class Supplier(models.Model):
    vendor = models.ForeignKey('vendors.Vendor', on_delete=models.PROTECT, related_name='suppliers')
    name = models.CharField(max_length=150)
    contact_person = models.CharField(max_length=150, blank=True)
    phone = models.CharField(max_length=30, blank=True)
    email = models.EmailField(blank=True)
    address = models.TextField(blank=True)
    notes = models.TextField(blank=True)
    # Inactive suppliers are hidden from the purchase form but keep their history
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['name']
        constraints = [
            models.UniqueConstraint(Lower('name'), 'vendor', name='unique_supplier_name_per_vendor'),
        ]

    def __str__(self):
        return self.name


class Purchase(models.Model):
    vendor = models.ForeignKey('vendors.Vendor', on_delete=models.PROTECT, related_name='purchases')
    # Shown as PUR-00012; counts up per shop
    number = models.PositiveIntegerField()
    # Optional: stock bought at a market or from a one-off seller may have no supplier on record
    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT, null=True, blank=True, related_name='purchases')
    purchase_date = models.DateField()
    invoice_number = models.CharField(max_length=100, blank=True, help_text="The supplier's invoice or delivery note number")
    notes = models.TextField(blank=True)
    total = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0'))
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-purchase_date', '-number']
        constraints = [
            models.UniqueConstraint(fields=['vendor', 'number'], name='unique_purchase_number_per_vendor'),
        ]
        indexes = [
            models.Index(fields=['vendor', '-purchase_date'], name='purchases_vendor_date_idx'),
        ]

    def __str__(self):
        return self.reference

    @property
    def reference(self):
        return f'PUR-{self.number:05d}'


class PurchaseItem(models.Model):
    purchase = models.ForeignKey(Purchase, on_delete=models.CASCADE, related_name='items')
    product = models.ForeignKey('products.Product', on_delete=models.PROTECT, related_name='purchase_items')
    quantity = models.PositiveIntegerField()
    unit_cost = models.DecimalField(max_digits=12, decimal_places=2)
    total_cost = models.DecimalField(max_digits=14, decimal_places=2)

    class Meta:
        ordering = ['id']

    def __str__(self):
        return f'{self.quantity} × {self.product}'


class SupplierPayment(models.Model):
    METHODS = (
        ('cash', 'Cash'),
        ('bank', 'Bank transfer'),
        ('mobile', 'Mobile money'),
        ('other', 'Other'),
    )

    purchase = models.ForeignKey(Purchase, on_delete=models.CASCADE, related_name='payments')
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    paid_on = models.DateField()
    method = models.CharField(max_length=10, choices=METHODS, default='cash')
    reference = models.CharField(max_length=100, blank=True, help_text='Receipt, transfer or transaction number')
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['paid_on', 'id']

    def __str__(self):
        return f'{self.amount} for {self.purchase}'
