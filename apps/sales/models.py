from django.db import models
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

    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default='pending')
    receipt_number = models.CharField(max_length=50, unique=True)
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
        ]

    def clean(self):
        """Validate sale data"""
        if self.cash_received and self.cash_received < self.total:
            raise ValidationError("Cash received cannot be less than total amount")
        
        if self.payment_method != 'cash':
            raise ValidationError("Only cash payments are accepted")

    def save(self, *args, **kwargs):
        # Auto-generate receipt number
        if not self.receipt_number:
            self.receipt_number = f"RCP-{timezone.now().strftime('%Y%m%d')}-{random.randint(10000, 99999)}"
        
        # Ensure payment method is cash
        self.payment_method = 'cash'
        
        # Calculate change if cash received
        if self.cash_received and self.cash_received >= self.total:
            self.change_amount = self.cash_received - self.total
        
        self.clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"Sale {self.receipt_number} - TZS {self.total:,.2f}"


class SaleItem(models.Model):
    sale = models.ForeignKey(Sale, related_name='items', on_delete=models.CASCADE)
    product = models.ForeignKey('products.Product', on_delete=models.CASCADE, related_name='sale_items')
    quantity = models.IntegerField()
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)
    total_price = models.DecimalField(max_digits=12, decimal_places=2)
    discount = models.DecimalField(max_digits=10, decimal_places=2, default=0)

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
        
        # Validate data
        self.clean()
        
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.product.name} x {self.quantity} = TZS {self.total_price:,.2f}"
