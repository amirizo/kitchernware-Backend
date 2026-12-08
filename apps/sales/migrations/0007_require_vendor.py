from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    """Step 3 of 3 for multi-vendor: every row must now have a shop."""

    dependencies = [
        ('sales', '0006_backfill_vendor'),
    ]

    operations = [
        migrations.AlterField(
            model_name='sale',
            name='vendor',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='sales', to='vendors.vendor'),
        ),
        migrations.AddIndex(model_name='sale', index=models.Index(fields=['vendor', 'status', '-created_at'], name='sales_vendor_status_idx')),
    ]
