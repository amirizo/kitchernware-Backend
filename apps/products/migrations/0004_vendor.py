from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    """Step 1 of 3 for multi-vendor: add the column, empty for now."""

    dependencies = [
        ('products', '0003_alter_product_barcode'),
        ('vendors', '0001_initial'),
    ]

    operations = [
        migrations.AddField(
            model_name='product',
            name='vendor',
            field=models.ForeignKey(null=True, on_delete=django.db.models.deletion.PROTECT, related_name='products', to='vendors.vendor'),
        ),
    ]
