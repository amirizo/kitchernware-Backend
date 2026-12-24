from decimal import Decimal

from rest_framework import serializers
from apps.inventory.movements import record as record_movement
from django.db import transaction
from .models import Sale, SaleItem
from apps.products.models import Product
from apps.products.serializers import ProductListSerializer
from apps.notifications.models import Notification
from apps.users.models import User
from apps.core.tenancy import same_vendor
from apps.offers.models import running_offer
from apps.vendors.exchange import saved_rate


def create_low_stock_notification(product):
    """Create notification when product stock is low"""
    try:
        # The shop's own administrators
        admin_users = User.objects.filter(role='admin', is_active=True, vendor_id=product.vendor_id)
        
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
    # Sent: what the cashier takes off this line by hand. Saved and returned: everything taken off
    # the line, i.e. its offer, that hand discount and its share of the sale's discount.
    discount = serializers.DecimalField(max_digits=10, decimal_places=2, required=False, default=Decimal('0'))

    class Meta:
        model = SaleItem
        fields = ['id', 'product', 'product_detail', 'quantity', 'unit_price', 'total_price', 'discount',
                  'offer_discount', 'offer_label', 'line_discount']
        read_only_fields = ['total_price', 'offer_discount', 'offer_label', 'line_discount']
        
    def validate_product(self, value):
        return same_vendor(self, value)

    def validate(self, data):
        product = data.get('product')
        quantity = data.get('quantity')
        
        if product and quantity:
            if product.stock < quantity:
                raise serializers.ValidationError(
                    f"Insufficient stock for {product.name}. Available: {product.stock}, Requested: {quantity}"
                )
        
        return data


def split_discount(discount, amounts):
    """
    Share a sale's discount over its lines in proportion to their amounts, to the cent, so that
    profit per product and category counts it. The shares always add up to the discount.
    """
    whole = sum(amounts)
    shares, running, given = [], Decimal('0'), Decimal('0')
    for amount in amounts:
        running += amount
        upto = (discount * running / whole).quantize(Decimal('0.01')) if whole else Decimal('0')
        shares.append(upto - given)
        given = upto
    return shares


def _seller_name(sale):
    """The seller's full name, or their email when no name is saved."""
    seller = sale.seller
    return (seller.get_full_name() or seller.email) if seller else ''


class SaleListSerializer(serializers.ModelSerializer):
    seller_name = serializers.SerializerMethodField()
    # Units sold in the sale, and the first few products with their photo, for the sales list
    items_count = serializers.SerializerMethodField()
    products = serializers.SerializerMethodField()
    product_count = serializers.SerializerMethodField()

    PREVIEW = 3

    def get_seller_name(self, sale):
        return _seller_name(sale)

    def get_items_count(self, sale):
        # items.all() uses the view's prefetch: no query per sale
        return sum(item.quantity for item in sale.items.all())

    def get_product_count(self, sale):
        """Different products in the sale (products lists only the first few)."""
        return len({item.product_id for item in sale.items.all()})

    def get_products(self, sale):
        seen, out = set(), []
        for item in sale.items.all():
            if item.product_id in seen:
                continue
            seen.add(item.product_id)
            out.append({'id': item.product_id, 'name': item.product.name, 'image': item.product.primary_image})
            if len(out) == self.PREVIEW:
                break
        return out

    class Meta:
        model = Sale
        fields = [
            'id', 'receipt_number', 'seller', 'seller_name', 'customer_name',
            'subtotal', 'tax', 'discount', 'total', 'payment_method',
            'status', 'created_at', 'items_count', 'products', 'product_count',
        ]


class SaleDetailSerializer(serializers.ModelSerializer):
    items = SaleItemSerializer(many=True, read_only=True)
    seller_name = serializers.SerializerMethodField()

    def get_seller_name(self, sale):
        return _seller_name(sale)

    class Meta:
        model = Sale
        fields = '__all__'
        # A sale is a financial record: editing only touches the customer details and notes.
        # Status changes go through the complete / cancel actions, which also move the stock.
        read_only_fields = [
            'vendor', 'seller', 'subtotal', 'tax', 'discount', 'total', 'payment_method',
            'cash_received', 'change_amount', 'cash_currency', 'cash_tendered', 'exchange_rate',
            'status', 'receipt_number',
        ]


class SaleCreateSerializer(serializers.ModelSerializer):
    items = SaleItemSerializer(many=True, write_only=True)

    class Meta:
        model = Sale
        fields = [
            'id', 'receipt_number', 'status', 'created_at', 'change_amount',
            'customer_name', 'customer_phone', 'subtotal', 'tax', 'discount', 'total', 'cash_received',
            'cash_currency', 'cash_tendered', 'exchange_rate', 'notes', 'items',
        ]
        # Returned after the sale is rung up, so the till can show and print the receipt
        read_only_fields = ['id', 'receipt_number', 'status', 'created_at', 'change_amount']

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
            
            if not product.is_active:
                raise serializers.ValidationError(f"{product.name} is archived and can't be sold.")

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
        user = self.context['request'].user
        discount = data.get('discount') or Decimal('0')

        # Sellers charge the listed price; lowering it would be a discount that skips the limit
        if user.role != 'admin':
            for item in data['items']:
                if item['unit_price'] != item['product'].price:
                    raise serializers.ValidationError({'items': [
                        f"The price of {item['product'].name} is now TSh {item['product'].price:,.0f}. "
                        "Refresh the page and try again."
                    ]})

        # Totals are worked out here rather than trusted from the till
        subtotal = offers = by_item = Decimal('0')
        for item in data['items']:
            line = item['unit_price'] * item['quantity']
            subtotal += line
            offer = running_offer(item['product'])
            off = offer.discount_for(item['unit_price'], item['quantity']) if offer else Decimal('0')
            item['offer_discount'] = off
            item['offer_label'] = offer.label if off else ''
            offers += off
            # What the cashier takes off this one line by hand, after its offer
            own = item.pop('discount', None) or Decimal('0')
            if own < 0:
                raise serializers.ValidationError({'items': ['Discount cannot be negative.']})
            if own > line - off:
                raise serializers.ValidationError({'items': [
                    f"The discount on {item['product'].name} is more than its price."
                ]})
            item['line_discount'] = own
            by_item += own
        # `discount` is what the cashier takes off the whole sale by hand, on top of offers and line discounts
        after_offers = subtotal - offers
        if discount < 0:
            raise serializers.ValidationError({'discount': ['Discount cannot be negative.']})
        if discount > after_offers - by_item:
            raise serializers.ValidationError({'discount': ['The discount is more than the sale.']})
        if user.role != 'admin':
            # Sellers can always discount. A shop limit above 0 caps every hand discount together,
            # per line and on the sale; 0 means no limit
            limit = user.vendor.max_seller_discount
            if limit and (discount + by_item) * 100 > after_offers * limit:
                raise serializers.ValidationError({'discount': [f'You can give up to {limit}% off.']})
        total = after_offers - by_item - discount + (data.get('tax') or Decimal('0'))
        if data['total'] != total:
            # The customer was shown another amount, e.g. an offer started or ended meanwhile
            raise serializers.ValidationError({'total': [
                'Prices or offers have changed. Check the new total and try again.'
            ]})
        # Saved as one figure: offers plus every hand discount
        data.update(subtotal=subtotal, discount=offers + by_item + discount, total=total)

        # The till sends the rate it showed the customer; the saved rate is what counts.
        # saved_rate() never waits for the internet, so neither does the till
        sent_rate = data.pop('exchange_rate', None)
        saved = saved_rate()
        rate = saved.buying if saved else None
        if data.get('cash_currency') == 'USD':
            if not rate:
                raise serializers.ValidationError({'cash_currency': ['There is no dollar rate yet. Try again in a moment.']})
            if sent_rate != rate:
                raise serializers.ValidationError({'exchange_rate': [
                    'The dollar rate has changed. Check the new amount and try again.'
                ]})
            tendered = data.get('cash_tendered')
            if tendered is None or tendered <= 0:
                raise serializers.ValidationError({'cash_tendered': ['Enter the dollars received.']})
            worth = (tendered * rate).quantize(Decimal('0.01'))
            # The till shows dollars to the nearest cent, so an amount that reads the same pays in full
            if abs(worth - total) <= rate * Decimal('0.005') + Decimal('0.01'):
                worth = total
            data['cash_received'] = worth
        else:
            data['cash_tendered'] = data.get('cash_received')
        data['exchange_rate'] = rate

        cash_received = data.get('cash_received')
        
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
        
        # Create the sale in the seller's shop
        seller = self.context['request'].user
        validated_data['vendor'] = seller.vendor
        sale = Sale.objects.create(seller=seller, **validated_data)

        # The sale-wide discount is shared over the lines by what they cost after their own discounts
        own = [i.pop('line_discount', Decimal('0')) for i in items_data]
        manual = sale.discount - sum(i['offer_discount'] for i in items_data) - sum(own)
        shares = split_discount(manual, [
            i['unit_price'] * i['quantity'] - i['offer_discount'] - mine for i, mine in zip(items_data, own)
        ])
        shares = [share + mine for share, mine in zip(shares, own)]

        # Create sale items and reduce stock
        for item_data, share, mine in zip(items_data, shares, own):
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
            sale_item = SaleItem.objects.create(
                sale=sale, discount=item_data['offer_discount'] + share, line_discount=mine, **item_data,
            )
            record_movement(
                current_product, 'sale', quantity, user=sale.seller,
                unit_price=sale_item.unit_price, reference=sale.receipt_number,
            )

        return sale
