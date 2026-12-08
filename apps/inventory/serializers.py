from rest_framework import serializers
from .models import InventoryTransaction


class InventoryTransactionSerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(source='product.name', read_only=True)
    type_label = serializers.CharField(source='get_transaction_type_display', read_only=True)
    created_by_name = serializers.SerializerMethodField()

    class Meta:
        model = InventoryTransaction
        fields = [
            'id', 'product', 'product_name', 'transaction_type',
            'quantity', 'unit_price', 'total_amount', 'reference_number',
            'notes', 'created_by', 'created_by_name', 'type_label', 'created_at'
        ]
        read_only_fields = ['created_by', 'created_at']

    def get_created_by_name(self, obj):
        u = obj.created_by
        return (u.get_full_name() or u.email) if u else ''

    def create(self, validated_data):
        validated_data['created_by'] = self.context['request'].user
        return super().create(validated_data)
