from decimal import Decimal

from django.test import TestCase
from rest_framework.test import APIClient

from apps.users.models import User
from apps.vendors.models import Vendor

from .models import Product


class AutomaticSkuTests(TestCase):
    """A new product needs no SKU: its generated barcode doubles as one."""

    def setUp(self):
        self.shop = Vendor.objects.create(name='Shop A')
        self.admin = User.objects.create_user(
            username='adm', email='adm@example.com', password='x', vendor=self.shop, role='admin')
        self.client = APIClient()
        self.client.force_authenticate(self.admin)

    def create(self, **extra):
        body = {'name': 'Frying pan', 'price': '25000', 'cost_price': '15000', 'stock': 3, 'min_stock': 1, **extra}
        return self.client.post('/api/products/', body, format='multipart')

    def test_sku_left_out_or_blank_becomes_the_barcode(self):
        for extra in ({}, {'sku': ''}, {'sku': '   '}):
            res = self.create(**extra)
            self.assertEqual(res.status_code, 201, res.content)
            product = Product.objects.get(pk=res.data['id'])
            self.assertTrue(product.barcode)
            self.assertEqual(product.sku, product.barcode)

    def test_typed_sku_is_kept(self):
        res = self.create(sku='PAN-01')
        self.assertEqual(res.status_code, 201, res.content)
        product = Product.objects.get(pk=res.data['id'])
        self.assertEqual(product.sku, 'PAN-01')
        self.assertTrue(product.barcode)

    def test_editing_cannot_blank_the_sku(self):
        pid = self.create(sku='PAN-01').data['id']
        res = self.client.patch(f'/api/products/{pid}/', {'sku': ''}, format='multipart')
        self.assertEqual(res.status_code, 400)
        self.assertEqual(Product.objects.get(pk=pid).sku, 'PAN-01')
