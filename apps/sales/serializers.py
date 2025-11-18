from rest_framework import serializers
from django.db import transaction
from .models import Sale, SaleItem
from apps.products.models import Product
from apps.products.serializers import ProductListSerializer
from apps.notifications.models import Notification
from apps.users.models import User


def create_low_stock_notification(product):
    """Create notification when product stock is low"""
    try:
        # Get all admin users
        admin_users = User.objects.filter(role='admin', is_active=True)
        
        for admin in admin_users:
            # Check if notification already exists for this product and user
            existing_notification = Notification.objects.filter(
                user=admin,
                title__icontains=f"Low Stock Alert - {product.name}",
                is_read=False
            ).exists()
            
            if not existing_notification:
                Notification.objects.create(
                    user=admin,
                    title=f"Low Stock Alert - {product.name}",
                    message=f"Product '{product.name}' (SKU: {product.sku}) is running low. Current stock: {product.stock} units, Minimum required: {product.min_stock} units.",
                    type='warning'
                )
    except Exception as e:
        # Log error but don't break the sale process
        print(f"Failed to create low stock notification: {e}")


class SaleItemSerializer(serializers.ModelSerializer):
    product_detail = ProductListSerializer(source='product', read_only=True)

    class Meta:
        model = SaleItem
        fields = ['id', 'product', 'product_detail', 'quantity', 'unit_price', 'total_price', 'discount']
        
    def validate(self, data):
        product = data.get('product')
        quantity = data.get('quantity')
        
        if product and quantity:
            if product.stock < quantity:
                raise serializers.ValidationError(
                    f"Insufficient stock for {product.name}. Available: {product.stock}, Requested: {quantity}"
                )
        
        return data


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

    def validate_payment_method(self, value):
        """Ensure only cash payment is allowed"""
        if value and value != 'cash':
            raise serializers.ValidationError("Only cash payments are accepted.")
        return 'cash'  # Always set to cash
    
    def validate_items(self, items_data):
        """Validate all items have sufficient stock"""
        if not items_data:
            raise serializers.ValidationError("Sale must contain at least one item.")
        
        for item_data in items_data:
            product = item_data.get('product')
            quantity = item_data.get('quantity')
            
            if not product:
                raise serializers.ValidationError("Product is required for each item.")
            
            if not quantity or quantity <= 0:
                raise serializers.ValidationError("Quantity must be greater than 0.")
            
            # Check stock availability
            if product.stock < quantity:
                raise serializers.ValidationError(
                    f"Insufficient stock for {product.name}. Available: {product.stock}, Requested: {quantity}"
                )
        
        return items_data

    def validate_cash_received(self, value):
        """Validate cash received is sufficient"""
        if value is not None and value < 0:
            raise serializers.ValidationError("Cash received cannot be negative.")
        return value

    def validate(self, data):
        """Additional validation for the entire sale"""
        cash_received = data.get('cash_received')
        total = data.get('total')
        
        # If cash received is provided, it should be >= total
        if cash_received is not None and cash_received < total:
            raise serializers.ValidationError(
                f"Cash received ({cash_received}) is less than total amount ({total})."
            )
        
        return data

    @transaction.atomic
    def create(self, validated_data):
        """Create sale and reduce stock atomically"""
        items_data = validated_data.pop('items', [])
        
        # Set payment method to cash (only allowed method)
        validated_data['payment_method'] = 'cash'
        
        # Calculate change amount if cash received is provided
        cash_received = validated_data.get('cash_received')
        total = validated_data.get('total')
        
        if cash_received is not None and cash_received >= total:
            validated_data['change_amount'] = cash_received - total
            # If full payment received, mark as completed
            validated_data['status'] = 'completed'
        
        # Create the sale
        sale = Sale.objects.create(seller=self.context['request'].user, **validated_data)

        # Create sale items and reduce stock
        for item_data in items_data:
            product = item_data['product']
            quantity = item_data['quantity']
            
            # Double-check stock availability (in case of concurrent requests)
            current_product = Product.objects.select_for_update().get(id=product.id)
            if current_product.stock < quantity:
                raise serializers.ValidationError(
                    f"Insufficient stock for {current_product.name}. Available: {current_product.stock}"
                )
            
            # Reduce stock
            current_product.stock -= quantity
            current_product.save(update_fields=['stock'])
            
            # Check if stock is now low and create notification
            if current_product.stock <= current_product.min_stock:
                create_low_stock_notification(current_product)
            
            # Create sale item
            SaleItem.objects.create(sale=sale, **item_data)

        return sale
