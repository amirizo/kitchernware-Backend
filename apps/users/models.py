from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    USER_ROLES = (
        ('superadmin', 'Platform administrator'),
        ('admin', 'Administrator'),
        ('seller', 'Seller'),
    )

    # The shop this person works for. Empty only for platform administrators.
    vendor = models.ForeignKey(
        'vendors.Vendor', on_delete=models.PROTECT, null=True, blank=True, related_name='members'
    )

    email = models.EmailField(unique=True)
    role = models.CharField(max_length=12, choices=USER_ROLES, default='seller')
    phone = models.CharField(max_length=20, blank=True)
    address = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    avatar = models.ImageField(upload_to='avatars/', blank=True, null=True)

    # Seller-specific fields
    employee_id = models.CharField(max_length=50, blank=True, null=True)  # unique within a shop
    department = models.CharField(max_length=100, blank=True)
    hire_date = models.DateField(null=True, blank=True)
    salary = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    commission_rate = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    total_sales = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    last_login_ip = models.GenericIPAddressField(null=True, blank=True)

    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = ['username', 'role']

    class Meta:
        ordering = ['-date_joined']
        indexes = [
            models.Index(fields=['email']),
            models.Index(fields=['role']),
            models.Index(fields=['-date_joined']),
            models.Index(fields=['vendor', 'role'], name='users_user_vendor_role_idx'),
        ]
        constraints = [
            models.UniqueConstraint(fields=['vendor', 'employee_id'], name='unique_employee_id_per_vendor'),
        ]

    def __str__(self):
        return f"{self.get_full_name()} ({self.email})"
