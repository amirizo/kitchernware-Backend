from rest_framework import serializers
from .models import User


class VendorField(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()
    slug = serializers.CharField()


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
            'salary', 'commission_rate'
        ]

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
        user = User.objects.create_user(**validated_data)
        if password:
            user.set_password(password)
            user.save()
        return user

    def update(self, instance, validated_data):
        password = validated_data.pop('password', None)
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        if password:
            instance.set_password(password)
        instance.save()
        return instance


class OwnProfileSerializer(serializers.ModelSerializer):
    """What people may change about themselves. Role, pay and shop are set by an administrator."""

    class Meta:
        model = User
        fields = ['username', 'email', 'first_name', 'last_name', 'phone', 'address', 'avatar']
