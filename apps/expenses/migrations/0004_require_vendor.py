from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    """Step 3 of 3 for multi-vendor: every row must now have a shop."""

    dependencies = [
        ('expenses', '0003_backfill_vendor'),
    ]

    operations = [
        migrations.AlterField(
            model_name='expense',
            name='vendor',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='expenses', to='vendors.vendor'),
        ),
        migrations.AddIndex(model_name='expense', index=models.Index(fields=['vendor', '-date'], name='expenses_vendor_date_idx')),
    ]
