from django.db import transaction
from django.utils import timezone
from rest_framework import serializers

from apps.core.tenancy import same_vendor
from apps.products.models import Product

from .models import Offer


class OfferSerializer(serializers.ModelSerializer):
    """Create takes `products` (one or many) and makes one offer for each; editing keeps the product."""
    products = serializers.PrimaryKeyRelatedField(
        many=True, write_only=True, required=False, allow_empty=False, queryset=Product.objects.all())
    name = serializers.CharField(max_length=60, error_messages={
        'required': 'Give the offer a name.', 'blank': 'Give the offer a name.'})
    product_name = serializers.CharField(source='product.name', read_only=True)
    product_price = serializers.DecimalField(source='product.price', max_digits=10, decimal_places=2, read_only=True)
    product_cost = serializers.DecimalField(source='product.cost_price', max_digits=10, decimal_places=2, read_only=True)
    product_image = serializers.CharField(source='product.primary_image', read_only=True)
    label = serializers.CharField(read_only=True)
    status = serializers.CharField(read_only=True)

    class Meta:
        model = Offer
        fields = [
            'id', 'name', 'product', 'products', 'product_name', 'product_price', 'product_cost', 'product_image',
            'kind', 'buy', 'get', 'value', 'starts_on', 'ends_on', 'label', 'status', 'created_at',
        ]
        read_only_fields = ['product', 'created_at']

    def validate_products(self, products):
        products = list(dict.fromkeys(products))
        for product in products:
            same_vendor(self, product)
        return products

    def validate(self, data):
        def current(name):
            return data.get(name, getattr(self.instance, name, None))

        if self.instance is None and not data.get('products'):
            raise serializers.ValidationError({'products': ['Pick at least one product.']})

        kind, value = current('kind'), current('value')
        if kind == 'bxgy':
            for name in ('buy', 'get'):
                if not 1 <= (current(name) or 0) <= 100:
                    raise serializers.ValidationError({name: ['Enter a number from 1 to 100.']})
            data['value'] = None
        else:
            data['buy'] = data['get'] = None
            if not value or value <= 0:
                raise serializers.ValidationError({'value': ['Enter a number above 0.']})
            # An amount typed in dollars is rarely a whole number of shillings
            if kind == 'percent' and value != value.to_integral_value():
                raise serializers.ValidationError({'value': ['Enter a whole percentage.']})
            if kind == 'percent' and value > 99:
                raise serializers.ValidationError({'value': ['Enter a percentage from 1 to 99.']})
            if kind == 'amount':
                for product in data.get('products') or [self.instance.product]:
                    if value >= product.price:
                        raise serializers.ValidationError({'value': [
                            f'{product.name} sells for TSh {product.price:,.0f}. The discount must be less than that.'
                        ]})

        starts, ends = current('starts_on') or timezone.localdate(), current('ends_on')
        if ends and ends < starts:
            raise serializers.ValidationError({'ends_on': ['The last day is before the first day.']})
        return data

    @transaction.atomic
    def create(self, validated_data):
        products = validated_data.pop('products')
        # An ended offer makes way for a new one; a running or scheduled one must be edited or removed
        existing = Offer.objects.filter(product__in=products).select_related('product')
        taken = [o.product.name for o in existing if o.status != 'ended']
        if taken:
            more = f' and {len(taken) - 1} more' if len(taken) > 1 else ''
            raise serializers.ValidationError({'products': [
                f'{taken[0]}{more} already {"have" if more else "has"} an offer. Edit or remove it first.'
            ]})
        existing.delete()
        return [Offer.objects.create(product=product, **validated_data) for product in products]

    def update(self, instance, validated_data):
        validated_data.pop('products', None)
        return super().update(instance, validated_data)
