from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    """Step 3 of 3 for multi-vendor: every row must now have a shop."""

    dependencies = [
        ('products', '0005_backfill_vendor'),
    ]

    operations = [
        migrations.AlterField(
            model_name='product',
            name='vendor',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='products', to='vendors.vendor'),
        ),
        migrations.AlterField(model_name='product', name='sku', field=models.CharField(max_length=100)),
        migrations.AddIndex(model_name='product', index=models.Index(fields=['vendor', 'is_active'], name='products_vendor_active_idx')),
        migrations.AddConstraint(model_name='product', constraint=models.UniqueConstraint(fields=('vendor', 'sku'), name='unique_sku_per_vendor')),
    ]
