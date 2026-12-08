from django.db import migrations

from apps.vendors.migration_utils import assign_default_vendor


class Migration(migrations.Migration):
    """Step 2 of 3 for multi-vendor: existing rows belong to the original shop."""

    dependencies = [
        ('products', '0004_vendor'),
    ]

    operations = [
        migrations.RunPython(assign_default_vendor('products', 'product'), migrations.RunPython.noop),
    ]
