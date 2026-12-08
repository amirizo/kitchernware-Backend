from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    """Step 1 of 3 for multi-vendor: add the column, empty for now."""

    dependencies = [
        ('settings', '0001_initial'),
        ('vendors', '0001_initial'),
    ]

    operations = [
        migrations.AddField(
            model_name='systemsettings',
            name='vendor',
            field=models.ForeignKey(null=True, on_delete=django.db.models.deletion.PROTECT, related_name='settings', to='vendors.vendor'),
        ),
    ]
