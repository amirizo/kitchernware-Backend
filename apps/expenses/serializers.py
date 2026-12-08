from rest_framework import serializers
from .models import BUILT_IN_CATEGORIES, Expense, ExpenseCategory


class ExpenseSerializer(serializers.ModelSerializer):
    category_label = serializers.CharField(read_only=True)

    class Meta:
        model = Expense
        fields = ['id', 'date', 'category', 'category_label', 'description', 'amount', 'created_at']
        read_only_fields = ['id', 'created_at']

    def validate_amount(self, value):
        if value <= 0:
            raise serializers.ValidationError('Amount must be greater than 0.')
        return value

    def validate_category(self, value):
        if value in dict(BUILT_IN_CATEGORIES):
            return value
        # Unchanged on edit: keep it even if the custom category was renamed or removed since
        if self.instance is not None and self.instance.category == value:
            return value
        vendor_id = getattr(self.context['request'].user, 'vendor_id', None)
        if ExpenseCategory.objects.filter(vendor_id=vendor_id, name=value).exists():
            return value
        raise serializers.ValidationError('Choose a category from the list.')


class ExpenseCategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = ExpenseCategory
        fields = ['id', 'name']

    def validate_name(self, value):
        name = ' '.join(value.split())
        if not name:
            raise serializers.ValidationError('Enter a name.')
        taken = {k.lower() for k, _ in BUILT_IN_CATEGORIES} | {l.lower() for _, l in BUILT_IN_CATEGORIES}
        vendor_id = self.context['request'].user.vendor_id
        others = ExpenseCategory.objects.filter(vendor_id=vendor_id, name__iexact=name)
        if self.instance is not None:
            others = others.exclude(pk=self.instance.pk)
        if name.lower() in taken or others.exists():
            raise serializers.ValidationError('This category already exists.')
        return name
