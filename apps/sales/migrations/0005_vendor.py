from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    """Step 1 of 3 for multi-vendor: add the column, empty for now."""

    dependencies = [
        ('sales', '0004_backfill_saleitem_unit_cost'),
        ('vendors', '0001_initial'),
    ]

    operations = [
        migrations.AddField(
            model_name='sale',
            name='vendor',
            field=models.ForeignKey(null=True, on_delete=django.db.models.deletion.PROTECT, related_name='sales', to='vendors.vendor'),
        ),
    ]
