"""
Stock movement log. Every change to a product's stock goes through record() so the
product page can show a complete history.

Quantities are stored as positive numbers; the transaction type gives the direction:
    purchase / return  -> stock in
    sale               -> stock out
    adjustment         -> signed (negative = stock removed)
"""
from decimal import Decimal

from .models import InventoryTransaction


def record(product, kind, quantity, user=None, unit_price=None, reference='', notes=''):
    if not quantity:
        return None
    price = Decimal(str(unit_price if unit_price is not None else product.cost_price or 0))
    return InventoryTransaction.objects.create(
        product=product,
        transaction_type=kind,
        quantity=quantity,
        unit_price=price,
        total_amount=price * abs(quantity),
        reference_number=reference[:100],
        notes=notes,
        created_by=user,
    )
