from django.db import migrations, models


def create_default_vendor(apps, schema_editor):
    """Existing installs had one shop: give its data a vendor so nothing is orphaned."""
    Vendor = apps.get_model('vendors', 'Vendor')
    User = apps.get_model('users', 'User')
    if User.objects.exists() and not Vendor.objects.exists():
        Vendor.objects.create(name='KitchenWare', slug='kitchenware')


class Migration(migrations.Migration):
    initial = True

    dependencies = [
        ('users', '0001_initial'),
    ]

    operations = [
        migrations.CreateModel(
            name='Vendor',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('name', models.CharField(max_length=150)),
                ('slug', models.SlugField(max_length=80, unique=True)),
                ('email', models.EmailField(blank=True, max_length=254)),
                ('phone', models.CharField(blank=True, max_length=30)),
                ('address', models.TextField(blank=True)),
                ('is_active', models.BooleanField(default=True)),
                ('notes', models.TextField(blank=True, help_text='Internal notes, visible to platform admins only')),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
            ],
            options={'ordering': ['name']},
        ),
        migrations.RunPython(create_default_vendor, migrations.RunPython.noop),
    ]
