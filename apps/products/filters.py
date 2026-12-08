import django_filters
from django.db import models
from .models import Product


class ProductFilter(django_filters.FilterSet):
    # Accepts a category id (what the app sends) or part of a name
    category = django_filters.CharFilter(method='filter_category')
    min_price = django_filters.NumberFilter(field_name='price', lookup_expr='gte')
    max_price = django_filters.NumberFilter(field_name='price', lookup_expr='lte')
    in_stock = django_filters.BooleanFilter(method='filter_in_stock')
    low_stock = django_filters.BooleanFilter(method='filter_low_stock')
    # in_stock: above the alert level · low: 1..alert level · out: none left
    stock_status = django_filters.ChoiceFilter(
        method='filter_stock_status', choices=[('in_stock', 'In stock'), ('low', 'Low'), ('out', 'Out')]
    )

    # has_photo=false: products still waiting for a picture (the "Add photos" list)
    has_photo = django_filters.BooleanFilter(method='filter_has_photo')

    class Meta:
        model = Product
        fields = ['category', 'is_active', 'min_price', 'max_price']

    def filter_has_photo(self, queryset, name, value):
        if value is None:
            return queryset
        return queryset.filter(images__isnull=not value).distinct()

    def filter_in_stock(self, queryset, name, value):
        if value:
            return queryset.filter(stock__gt=0)
        return queryset

    def filter_low_stock(self, queryset, name, value):
        if value:
            return queryset.filter(stock__lte=models.F('min_stock'))
        return queryset

    def filter_category(self, queryset, name, value):
        value = (value or '').strip()
        if not value:
            return queryset
        if value.isdigit():
            return queryset.filter(category_id=int(value))
        return queryset.filter(category__name__icontains=value)

    def filter_stock_status(self, queryset, name, value):
        if value == 'in_stock':
            return queryset.filter(stock__gt=models.F('min_stock'))
        if value == 'low':
            return queryset.filter(stock__gt=0, stock__lte=models.F('min_stock'))
        if value == 'out':
            return queryset.filter(stock__lte=0)
        return queryset
