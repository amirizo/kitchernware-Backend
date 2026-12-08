from django.db import migrations
from django.db.models import OuterRef, Subquery


def backfill(apps, schema_editor):
    """Past sales had no cost snapshot; use the product's current cost price as the best estimate."""
    SaleItem = apps.get_model('sales', 'SaleItem')
    Product = apps.get_model('products', 'Product')
    cost = Product.objects.filter(pk=OuterRef('product_id')).values('cost_price')[:1]
    SaleItem.objects.filter(unit_cost__isnull=True).update(unit_cost=Subquery(cost))


class Migration(migrations.Migration):
    dependencies = [
        ('sales', '0003_saleitem_unit_cost'),
        ('products', '0002_product_received_date_alter_product_barcode_and_more'),
    ]
    operations = [migrations.RunPython(backfill, migrations.RunPython.noop)]
