from django.db import models
from django.contrib.auth import get_user_model

User = get_user_model()


BUILT_IN_CATEGORIES = [
    ('rent', 'Rent'),
    ('salaries', 'Salaries & wages'),
    ('utilities', 'Utilities'),
    ('transport', 'Transport'),
    ('marketing', 'Marketing'),
    ('supplies', 'Supplies'),
    ('maintenance', 'Maintenance'),
    ('taxes', 'Taxes & licences'),
    ('other', 'Other'),
]


class ExpenseCategory(models.Model):
    """A category a shop added on top of the built-in ones. Expenses store its name."""

    vendor = models.ForeignKey('vendors.Vendor', on_delete=models.CASCADE, related_name='expense_categories')
    name = models.CharField(max_length=50)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['name']
        constraints = [models.UniqueConstraint(fields=['vendor', 'name'], name='expense_category_unique_per_vendor')]

    def __str__(self):
        return self.name


class Expense(models.Model):
    """A business running cost (rent, salaries, transport...) used for the profit & loss report."""

    # Built-in keys, or the name of one of the shop's ExpenseCategory rows
    CATEGORY_CHOICES = BUILT_IN_CATEGORIES

    vendor = models.ForeignKey('vendors.Vendor', on_delete=models.PROTECT, related_name='expenses')
    date = models.DateField()
    category = models.CharField(max_length=50, default='other')
    description = models.CharField(max_length=255, blank=True)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-date', '-created_at']
        indexes = [models.Index(fields=['-date']), models.Index(fields=['vendor', '-date'], name='expenses_vendor_date_idx')]

    @property
    def category_label(self):
        return dict(BUILT_IN_CATEGORIES).get(self.category, self.category)

    def __str__(self):
        return f"{self.category_label} {self.amount} on {self.date}"
