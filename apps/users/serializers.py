from rest_framework import serializers
from apps.vendors.subscription import state
from .models import User
from .security import set_new_password


class VendorField(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()
    slug = serializers.CharField()
    # The shop's logo for the sidebar, or null
    logo = serializers.ImageField(read_only=True)
    # What the shop's screens show amounts in, and today's TZS for one US dollar (null if unknown)
    currency = serializers.CharField()
    usd_rate = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)
    # The lower rate the till counts dollar cash at
    usd_cash_rate = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)
    subscription = serializers.SerializerMethodField()

    def get_subscription(self, vendor):
        return state(vendor)


class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = [
            'id', 'username', 'email', 'first_name', 'last_name', 'phone', 'address', 'role', 'avatar',
            'employee_id', 'department', 'is_active', 'date_joined',
        ]
        # The list view must show account status, but status changes go through UserCreateUpdateSerializer
        read_only_fields = ['employee_id', 'department', 'is_active', 'date_joined']


class UserDetailSerializer(serializers.ModelSerializer):
    vendor = VendorField(read_only=True)

    class Meta:
        model = User
        fields = [
            'id', 'username', 'email', 'first_name', 'last_name', 'phone', 'address',
            'role', 'avatar', 'employee_id', 'department', 'hire_date', 'salary',
            'commission_rate', 'total_sales', 'is_active', 'date_joined', 'last_login', 'vendor',
        ]
        read_only_fields = ['last_login', 'vendor']


class UserCreateUpdateSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, required=False)

    class Meta:
        model = User
        fields = [
            'username', 'email', 'password', 'first_name', 'last_name', 'phone',
            'address', 'role', 'avatar', 'employee_id', 'department', 'hire_date',
            'salary', 'commission_rate', 'is_active'
        ]
        # Sign-in is by email; a username is made from it when none is given
        extra_kwargs = {'username': {'required': False}}

    def _unique_username(self, email):
        base = (email.split('@')[0] or 'user')[:140]
        candidate, n = base, 1
        while User.objects.filter(username=candidate).exists():
            n += 1
            candidate = f'{base}{n}'
        return candidate

    def validate_role(self, value):
        # Shop admins manage their own team; platform administrators are created separately
        if value not in ('admin', 'seller'):
            raise serializers.ValidationError('Choose admin or seller.')
        return value

    def validate_employee_id(self, value):
        value = (value or '').strip() or None
        request = self.context.get('request')
        vendor_id = self.instance.vendor_id if self.instance else getattr(getattr(request, 'user', None), 'vendor_id', None)
        if value and User.objects.filter(vendor_id=vendor_id, employee_id=value).exclude(pk=getattr(self.instance, 'pk', None)).exists():
            raise serializers.ValidationError('Another team member already has this employee ID.')
        return value

    def create(self, validated_data):
        password = validated_data.pop('password', None)
        if not validated_data.get('username'):
            validated_data['username'] = self._unique_username(validated_data.get('email', ''))
        user = User.objects.create_user(**validated_data)
        if password:
            user.set_password(password)
            user.save()
        return user

    def update(self, instance, validated_data):
        password = validated_data.pop('password', None)
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()
        if password:
            set_new_password(instance, password, by_admin=True)
        return instance


class OwnProfileSerializer(serializers.ModelSerializer):
    """What people may change about themselves. Role, pay and shop are set by an administrator."""

    class Meta:
        model = User
        fields = ['username', 'email', 'first_name', 'last_name', 'phone', 'address', 'avatar']
        # Whoever reads this mailbox can reset the password, so it isn't changed with a mere session
        read_only_fields = ['email']
