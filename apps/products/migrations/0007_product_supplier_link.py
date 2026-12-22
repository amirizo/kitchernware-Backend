"""
Product.supplier was free text; it now links to the shop's Supplier records.

Existing text is kept: each value is matched to a supplier of the same shop by name (ignoring
case and extra spaces), and a supplier is created for any name the shop doesn't have yet.
"""
from django.db import migrations, models
import django.db.models.deletion


def _key(name):
    return ' '.join(str(name).split()).lower()


def link_suppliers(apps, schema_editor):
    Product = apps.get_model('products', 'Product')
    Supplier = apps.get_model('purchases', 'Supplier')
    known = {}  # (vendor_id, key) -> supplier
    for s in Supplier.objects.order_by('-id'):  # oldest wins if names were ever duplicated
        known[(s.vendor_id, _key(s.name))] = s
    # Oldest product first: a new supplier is named as the first product wrote it
    for product in Product.objects.exclude(legacy_supplier='').order_by('id').only('id', 'vendor_id', 'legacy_supplier'):
        name = ' '.join(product.legacy_supplier.split())[:150]
        if not name:
            continue
        key = (product.vendor_id, _key(name))
        if key not in known:
            known[key] = Supplier.objects.create(vendor_id=product.vendor_id, name=name)
        Product.objects.filter(pk=product.pk).update(supplier=known[key])


def unlink_suppliers(apps, schema_editor):
    Product = apps.get_model('products', 'Product')
    for product in Product.objects.filter(supplier__isnull=False).select_related('supplier'):
        Product.objects.filter(pk=product.pk).update(legacy_supplier=product.supplier.name)


class Migration(migrations.Migration):

    dependencies = [
        ('products', '0006_require_vendor'),
        ('purchases', '0002_supplier_optional'),
    ]

    operations = [
        migrations.RenameField(model_name='product', old_name='supplier', new_name='legacy_supplier'),
        migrations.AddField(
            model_name='product',
            name='supplier',
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                related_name='products', to='purchases.supplier',
            ),
        ),
        migrations.RunPython(link_suppliers, unlink_suppliers),
        migrations.RemoveField(model_name='product', name='legacy_supplier'),
    ]
