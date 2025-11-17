from rest_framework import serializers
from .models import Sale, SaleItem
from apps.products.serializers import ProductListSerializer


class SaleItemSerializer(serializers.ModelSerializer):
    product_detail = ProductListSerializer(source='product', read_only=True)

    class Meta:
        model = SaleItem
        fields = ['id', 'product', 'product_detail', 'quantity', 'unit_price', 'total_price', 'discount']


class SaleListSerializer(serializers.ModelSerializer):
    seller_name = serializers.CharField(source='seller.get_full_name', read_only=True)

    class Meta:
        model = Sale
        fields = [
            'id', 'receipt_number', 'seller', 'seller_name', 'customer_name',
            'subtotal', 'tax', 'discount', 'total', 'payment_method',
            'status', 'created_at'
        ]


class SaleDetailSerializer(serializers.ModelSerializer):
    items = SaleItemSerializer(many=True, read_only=True)
    seller_name = serializers.CharField(source='seller.get_full_name', read_only=True)

    class Meta:
        model = Sale
        fields = '__all__'


class SaleCreateSerializer(serializers.ModelSerializer):
    items = SaleItemSerializer(many=True, write_only=True)

    class Meta:
        model = Sale
        fields = ['customer_name', 'customer_phone', 'subtotal', 'tax', 'discount', 'total', 'cash_received', 'notes', 'items']

    def create(self, validated_data):
        items_data = validated_data.pop('items', [])
        sale = Sale.objects.create(seller=self.context['request'].user, **validated_data)

        for item_data in items_data:
            SaleItem.objects.create(sale=sale, **item_data)

        return sale
