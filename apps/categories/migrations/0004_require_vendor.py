from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    """Step 3 of 3 for multi-vendor: every row must now have a shop."""

    dependencies = [
        ('categories', '0003_backfill_vendor'),
    ]

    operations = [
        migrations.AlterField(
            model_name='category',
            name='vendor',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='categories', to='vendors.vendor'),
        ),
        migrations.AddIndex(model_name='category', index=models.Index(fields=['vendor', 'sort_order'], name='categories_vendor_sort_idx')),
    ]
