from decimal import Decimal

from django.db import transaction
from django.db.models import Max

from apps.inventory.movements import record as record_movement
from apps.products.models import Product
from apps.vendors.models import Vendor

from .models import Purchase, PurchaseItem, SupplierPayment


@transaction.atomic
def receive(*, vendor, user, purchase_date, items, supplier=None, invoice_number='', notes='',
            amount_paid=Decimal('0'), payment_method='cash', payment_reference=''):
    """
    Record a delivery and put it into stock.

    items: [{'product': Product, 'quantity': int, 'unit_cost': Decimal}, ...]
    Each product's stock goes up, its cost price becomes the cost paid this time (the same rule
    the spreadsheet import uses), and the movement shows in its stock history as PUR-xxxxx.
    Products with no usual supplier yet get this purchase's supplier.
    """
    # Lock the shop row so two purchases saved at once cannot get the same number
    Vendor.objects.select_for_update().filter(pk=vendor.pk).first()
    number = (Purchase.objects.filter(vendor=vendor).aggregate(n=Max('number'))['n'] or 0) + 1

    purchase = Purchase.objects.create(
        vendor=vendor, number=number, supplier=supplier, purchase_date=purchase_date,
        invoice_number=invoice_number, notes=notes, created_by=user,
    )

    total = Decimal('0')
    for item in items:
        product = Product.objects.select_for_update().get(pk=item['product'].pk, vendor=vendor)
        quantity, unit_cost = item['quantity'], item['unit_cost']
        line = unit_cost * quantity
        total += line
        PurchaseItem.objects.create(
            purchase=purchase, product=product, quantity=quantity, unit_cost=unit_cost, total_cost=line,
        )

        product.stock += quantity
        product.cost_price = unit_cost
        product.received_date = purchase_date
        fields = ['stock', 'cost_price', 'received_date', 'updated_at']
        # A product with no usual supplier yet takes this one; a supplier chosen on the product
        # is kept, so a one-off delivery from someone else doesn't replace it
        if supplier and not product.supplier_id:
            product.supplier = supplier
            fields.append('supplier')
        product.save(update_fields=fields)
        record_movement(
            product, 'purchase', quantity, user=user, unit_price=unit_cost,
            reference=purchase.reference, notes=f'From {supplier.name}' if supplier else '',
        )

    purchase.total = total
    purchase.save(update_fields=['total'])

    if amount_paid and amount_paid > 0:
        SupplierPayment.objects.create(
            purchase=purchase, amount=amount_paid, paid_on=purchase_date, method=payment_method,
            reference=payment_reference, created_by=user,
        )
    return purchase


def payment_status(total, paid):
    if paid >= total:
        return 'paid'
    return 'partial' if paid > 0 else 'unpaid'
