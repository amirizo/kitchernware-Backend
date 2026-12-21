from django.apps import AppConfig


class ProductsConfig(AppConfig):
    name = 'apps.products'
    label = 'products'

    def ready(self):
        from . import signals  # noqa: F401  (connects the product-list cache clearing)
