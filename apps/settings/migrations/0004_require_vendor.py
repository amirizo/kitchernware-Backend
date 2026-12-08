from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    """Step 3 of 3 for multi-vendor: every row must now have a shop."""

    dependencies = [
        ('settings', '0003_backfill_vendor'),
    ]

    operations = [
        migrations.AlterField(
            model_name='systemsettings',
            name='vendor',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='settings', to='vendors.vendor'),
        ),
        migrations.AlterField(model_name='systemsettings', name='key', field=models.CharField(help_text='Setting key identifier (unique within a shop)', max_length=100)),
        migrations.AddConstraint(model_name='systemsettings', constraint=models.UniqueConstraint(fields=('vendor', 'key'), name='unique_setting_key_per_vendor')),
    ]
