from rest_framework import serializers
from .models import Category
from apps.core.tenancy import same_vendor


class CategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = Category
        fields = ['id', 'name', 'description', 'parent', 'is_active', 'sort_order', 'created_at', 'updated_at']

    def validate_parent(self, value):
        value = same_vendor(self, value)
        if value is not None and self.instance is not None and value.pk == self.instance.pk:
            raise serializers.ValidationError('A category cannot be its own parent.')
        return value
