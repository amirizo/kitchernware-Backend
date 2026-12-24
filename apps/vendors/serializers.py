from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.db import transaction
from rest_framework import serializers

from .exchange import saved_rate
from .models import Plan, Vendor
from .subscription import state

User = get_user_model()


def unique_username(email):
    base = (email.split('@')[0] or 'user')[:140]
    username, n = base, 1
    while User.objects.filter(username=username).exists():
        n += 1
        username = f'{base}{n}'
    return username


class VendorSerializer(serializers.ModelSerializer):
    """A shop as the platform admin sees it, with headline numbers."""
    members_count = serializers.IntegerField(read_only=True)
    products_count = serializers.IntegerField(read_only=True)
    sales_count = serializers.IntegerField(read_only=True)
    revenue = serializers.DecimalField(max_digits=16, decimal_places=2, read_only=True)
    last_sale_at = serializers.DateTimeField(read_only=True)
    owner = serializers.SerializerMethodField()
    subscription = serializers.SerializerMethodField()

    class Meta:
        model = Vendor
        fields = [
            'id', 'name', 'slug', 'email', 'phone', 'address', 'is_active', 'notes',
            'members_count', 'products_count', 'sales_count', 'revenue', 'last_sale_at', 'owner', 'subscription',
            'created_at', 'updated_at',
        ]
        read_only_fields = ['slug', 'created_at', 'updated_at']

    def get_subscription(self, vendor):
        # One lookup of the plan for a whole list of shops
        if 'plan' not in self.context:
            self.context['plan'] = Plan.current()
        return state(vendor, self.context['plan'])

    def get_owner(self, vendor):
        admin = vendor.members.filter(role='admin').order_by('date_joined').first()
        if not admin:
            return None
        return {'id': admin.id, 'name': admin.get_full_name() or admin.email, 'email': admin.email}


class VendorCreateSerializer(serializers.ModelSerializer):
    """Create a shop together with its first administrator, who then adds the rest of the team."""
    owner_first_name = serializers.CharField(write_only=True, max_length=150)
    owner_last_name = serializers.CharField(write_only=True, max_length=150, required=False, allow_blank=True)
    owner_email = serializers.EmailField(write_only=True)
    owner_phone = serializers.CharField(write_only=True, max_length=20, required=False, allow_blank=True)
    owner_password = serializers.CharField(write_only=True, min_length=8, style={'input_type': 'password'})

    class Meta:
        model = Vendor
        fields = [
            'id', 'name', 'email', 'phone', 'address', 'notes',
            'owner_first_name', 'owner_last_name', 'owner_email', 'owner_phone', 'owner_password',
        ]

    def validate_owner_email(self, value):
        if User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError('An account with this email already exists.')
        return value.lower()

    def validate_owner_password(self, value):
        validate_password(value)
        return value

    @transaction.atomic
    def create(self, validated_data):
        owner = {k[len('owner_'):]: validated_data.pop(k) for k in list(validated_data) if k.startswith('owner_')}
        vendor = Vendor.objects.create(**validated_data)
        user = User(
            vendor=vendor,
            role='admin',
            email=owner['email'],
            username=unique_username(owner['email']),
            first_name=owner['first_name'],
            last_name=owner.get('last_name', ''),
            phone=owner.get('phone', ''),
        )
        user.set_password(owner['password'])
        user.save()
        return vendor


class ShopSignupSerializer(VendorCreateSerializer):
    """Public sign-up: anyone can open a shop and becomes its first administrator."""

    class Meta(VendorCreateSerializer.Meta):
        fields = ['id', 'name', 'phone', 'owner_first_name', 'owner_last_name', 'owner_email', 'owner_password']

    def validate_name(self, value):
        value = value.strip()
        if len(value) < 2:
            raise serializers.ValidationError('Enter your shop name.')
        return value

    def create(self, validated_data):
        # The owner's email doubles as the shop's contact email until they change it in Settings
        validated_data.setdefault('email', validated_data.get('owner_email', ''))
        return super().create(validated_data)


class ShopProfileSerializer(serializers.ModelSerializer):
    """The signed-in user's own shop. Only its administrators may change it."""
    # Send a file to set it, or null to remove it
    logo = serializers.ImageField(required=False, allow_null=True)
    # When the dollar rate was published, and by whom
    usd_rate_at = serializers.SerializerMethodField()
    usd_rate_source = serializers.SerializerMethodField()
    subscription = serializers.SerializerMethodField()

    class Meta:
        model = Vendor
        fields = ['id', 'name', 'slug', 'email', 'phone', 'address', 'logo', 'max_seller_discount',
                  'currency', 'usd_rate', 'usd_cash_rate', 'usd_rate_at',
                  'usd_rate_source', 'subscription', 'alert_low_stock', 'alert_subscription', 'is_active', 'created_at']
        read_only_fields = ['id', 'slug', 'is_active', 'created_at']

    def get_subscription(self, vendor):
        return state(vendor)

    def get_usd_rate_at(self, vendor):
        found = saved_rate()
        return found.published_at if found else None

    def get_usd_rate_source(self, vendor):
        found = saved_rate()
        return found.source if found else None

    def validate_logo(self, value):
        if value and value.size > LOGO_MAX_BYTES:
            raise serializers.ValidationError('The logo must be 2 MB or smaller.')
        return value

    def update(self, instance, validated_data):
        old = instance.logo.name if instance.logo else None
        shop = super().update(instance, validated_data)
        # Don't leave the replaced file behind
        if 'logo' in validated_data and old and old != (shop.logo.name if shop.logo else None):
            shop.logo.storage.delete(old)
        return shop


LOGO_MAX_BYTES = 2 * 1024 * 1024


class VendorSummarySerializer(serializers.ModelSerializer):
    """What the app needs to show which shop a user belongs to."""

    class Meta:
        model = Vendor
        fields = ['id', 'name', 'slug', 'logo', 'currency', 'usd_rate', 'usd_cash_rate']
