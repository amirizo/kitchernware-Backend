from django.db import migrations


def assign_users(apps, schema_editor):
    # Platform admins have no shop; everyone else joins the existing shop
    User = apps.get_model('users', 'User')
    Vendor = apps.get_model('vendors', 'Vendor')
    vendor = Vendor.objects.order_by('id').first()
    if vendor:
        User.objects.filter(vendor__isnull=True).exclude(role='superadmin').update(vendor=vendor)



class Migration(migrations.Migration):

    dependencies = [
        ('users', '0002_vendor'),
    ]

    operations = [
        migrations.RunPython(assign_users, migrations.RunPython.noop),
    ]
