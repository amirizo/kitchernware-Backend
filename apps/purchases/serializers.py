from decimal import Decimal

from django.utils import timezone
from rest_framework import serializers

from apps.core.tenancy import same_vendor
from apps.products.models import Product

from .models import Purchase, PurchaseItem, Supplier, SupplierPayment
from .services import payment_status


MONEY = dict(max_digits=14, decimal_places=2)


class SupplierSerializer(serializers.ModelSerializer):
    # Filled in by the viewset's annotations
    purchases_count = serializers.IntegerField(read_only=True)
    total_purchased = serializers.DecimalField(read_only=True, **MONEY)
    total_paid = serializers.DecimalField(read_only=True, **MONEY)
    balance = serializers.SerializerMethodField()
    last_purchase_date = serializers.DateField(read_only=True)

    class Meta:
        model = Supplier
        fields = [
            'id', 'name', 'contact_person', 'phone', 'email', 'address', 'notes', 'is_active',
            'purchases_count', 'total_purchased', 'total_paid', 'balance', 'last_purchase_date',
            'created_at', 'updated_at',
        ]
        read_only_fields = ['created_at', 'updated_at']

    def get_balance(self, obj):
        total = getattr(obj, 'total_purchased', None)
        paid = getattr(obj, 'total_paid', None)
        if total is None:
            return None
        return str((total or Decimal('0')) - (paid or Decimal('0')))

    def validate_name(self, value):
        value = ' '.join(value.split())
        if not value:
            raise serializers.ValidationError('Enter the supplier name.')
        vendor_id = self.context['request'].user.vendor_id
        clash = Supplier.objects.filter(vendor_id=vendor_id, name__iexact=value)
        if self.instance:
            clash = clash.exclude(pk=self.instance.pk)
        if clash.exists():
            raise serializers.ValidationError('You already have a supplier with this name.')
        return value


class SupplierPaymentSerializer(serializers.ModelSerializer):
    created_by_name = serializers.SerializerMethodField()

    class Meta:
        model = SupplierPayment
        fields = ['id', 'amount', 'paid_on', 'method', 'reference', 'created_by_name', 'created_at']
        read_only_fields = ['created_at']

    def get_created_by_name(self, obj):
        u = obj.created_by
        return (u.get_full_name() or u.email) if u else ''

    def validate_amount(self, value):
        if value <= 0:
            raise serializers.ValidationError('Enter an amount above zero.')
        balance = self.context.get('balance')
        if balance is not None and value > balance:
            raise serializers.ValidationError(f'This is more than the {balance:,.2f} still owed.')
        return value

    def validate_paid_on(self, value):
        if value > timezone.localdate():
            raise serializers.ValidationError('The payment date cannot be in the future.')
        return value


class PurchaseItemSerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(source='product.name', read_only=True)
    product_sku = serializers.CharField(source='product.sku', read_only=True)
    product_unit = serializers.CharField(source='product.unit', read_only=True)
    product_image = serializers.SerializerMethodField()

    class Meta:
        model = PurchaseItem
        fields = [
            'id', 'product', 'product_name', 'product_sku', 'product_unit', 'product_image',
            'quantity', 'unit_cost', 'total_cost',
        ]

    def get_product_image(self, item):
        # Uses the prefetched images (see PurchaseViewSet) instead of a query per item
        image = next((i for i in item.product.images.all() if i.is_primary), None)
        return image.image.url if image and image.image else None


class PurchaseSerializer(serializers.ModelSerializer):
    """A purchase for lists and details. Only its paperwork can be edited, not what came in."""
    reference = serializers.CharField(read_only=True)
    supplier_name = serializers.SerializerMethodField()
    amount_paid = serializers.SerializerMethodField()
    balance = serializers.SerializerMethodField()
    payment_status = serializers.SerializerMethodField()
    items_count = serializers.SerializerMethodField()
    created_by_name = serializers.SerializerMethodField()

    class Meta:
        model = Purchase
        fields = [
            'id', 'reference', 'number', 'supplier', 'supplier_name', 'purchase_date', 'invoice_number', 'notes',
            'total', 'amount_paid', 'balance', 'payment_status', 'items_count', 'created_by_name',
            'created_at', 'updated_at',
        ]
        read_only_fields = ['number', 'total', 'created_at', 'updated_at']

    def get_supplier_name(self, obj):
        return obj.supplier.name if obj.supplier_id else None

    def _paid(self, obj):
        paid = getattr(obj, 'paid', None)  # annotated in the viewset
        if paid is None:
            paid = sum((p.amount for p in obj.payments.all()), Decimal('0'))
        return paid

    def get_amount_paid(self, obj):
        return str(self._paid(obj))

    def get_balance(self, obj):
        return str(obj.total - self._paid(obj))

    def get_payment_status(self, obj):
        return payment_status(obj.total, self._paid(obj))

    def get_items_count(self, obj):
        n = getattr(obj, 'items_n', None)
        return n if n is not None else obj.items.count()

    def get_created_by_name(self, obj):
        u = obj.created_by
        return (u.get_full_name() or u.email) if u else ''

    def validate_supplier(self, value):
        return same_vendor(self, value)  # None (no supplier) passes through

    def validate_purchase_date(self, value):
        if value > timezone.localdate():
            raise serializers.ValidationError('The purchase date cannot be in the future.')
        return value


class PurchaseDetailSerializer(PurchaseSerializer):
    items = PurchaseItemSerializer(many=True, read_only=True)
    payments = SupplierPaymentSerializer(many=True, read_only=True)

    class Meta(PurchaseSerializer.Meta):
        fields = PurchaseSerializer.Meta.fields + ['items', 'payments']


class NewPurchaseItemSerializer(serializers.Serializer):
    product = serializers.PrimaryKeyRelatedField(queryset=Product.objects.all())
    quantity = serializers.IntegerField(min_value=1)
    unit_cost = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal('0'))

    def validate_product(self, value):
        return same_vendor(self, value)


class NewPurchaseSerializer(serializers.Serializer):
    """Recording a delivery: what came in, from whom, and anything paid on the spot."""
    supplier = serializers.PrimaryKeyRelatedField(queryset=Supplier.objects.all(), required=False, allow_null=True, default=None)
    purchase_date = serializers.DateField()
    invoice_number = serializers.CharField(max_length=100, required=False, allow_blank=True, default='')
    notes = serializers.CharField(required=False, allow_blank=True, default='')
    items = NewPurchaseItemSerializer(many=True)
    amount_paid = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=Decimal('0'), required=False, default=Decimal('0'))
    payment_method = serializers.ChoiceField(choices=SupplierPayment.METHODS, required=False, default='cash')
    payment_reference = serializers.CharField(max_length=100, required=False, allow_blank=True, default='')

    def validate_supplier(self, value):
        value = same_vendor(self, value)
        if value is not None and not value.is_active:
            raise serializers.ValidationError('This supplier is inactive. Reactivate it on the Suppliers page first.')
        return value

    def validate_purchase_date(self, value):
        if value > timezone.localdate():
            raise serializers.ValidationError('The purchase date cannot be in the future.')
        return value

    def validate_items(self, items):
        if not items:
            raise serializers.ValidationError('Add at least one product.')
        seen = set()
        for item in items:
            if item['product'].pk in seen:
                raise serializers.ValidationError(f'{item["product"].name} is listed twice. Combine it into one line.')
            seen.add(item['product'].pk)
        return items

    def validate(self, data):
        total = sum((i['unit_cost'] * i['quantity'] for i in data['items']), Decimal('0'))
        if data['amount_paid'] > total:
            raise serializers.ValidationError({'amount_paid': f'This is more than the purchase total of {total:,.2f}.'})
        return data
