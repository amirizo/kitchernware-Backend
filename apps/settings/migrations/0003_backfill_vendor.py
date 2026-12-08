from django.db import migrations

from apps.vendors.migration_utils import assign_default_vendor


class Migration(migrations.Migration):
    """Step 2 of 3 for multi-vendor: existing rows belong to the original shop."""

    dependencies = [
        ('settings', '0002_vendor'),
    ]

    operations = [
        migrations.RunPython(assign_default_vendor('settings', 'systemsettings'), migrations.RunPython.noop),
    ]
