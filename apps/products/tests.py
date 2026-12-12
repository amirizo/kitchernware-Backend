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

    def test_extra_details_are_saved_and_listed_for_editing(self):
        pid = self.create().data['id']
        details = {'length': '30', 'width': '20', 'height': '5', 'weight': '1.5',
                   'brand': 'Tefal', 'material': 'Steel', 'supplier': 'Kariakoo'}
        res = self.client.put(f'/api/products/{pid}/', {
            'name': 'Frying pan', 'sku': 'PAN-01', 'price': '25000', 'cost_price': '15000', **details,
        }, format='multipart')
        self.assertEqual(res.status_code, 200, res.content)
        # The edit form is filled from the list, so the list must carry every editable detail
        listed = self.client.get('/api/products/').data
        row = next(r for r in listed['results'] if r['id'] == pid)
        for field in ('length', 'width', 'height', 'weight'):
            self.assertEqual(Decimal(row[field]), Decimal(details[field]))
        for field in ('brand', 'material', 'supplier'):
            self.assertEqual(row[field], details[field])

    def test_delete(self):
        pid = self.create().data['id']
        self.assertEqual(self.client.delete(f'/api/products/{pid}/').status_code, 204)
        self.assertFalse(Product.objects.filter(pk=pid).exists())

    def test_sold_product_is_refused_and_the_sale_is_untouched(self):
        from apps.sales.models import Sale, SaleItem
        pid = self.create().data['id']
        sale = Sale.objects.create(vendor=self.shop, seller=self.admin, subtotal=100, total=100, status='completed')
        SaleItem.objects.create(sale=sale, product_id=pid, quantity=1, unit_price=100)
        res = self.client.delete(f'/api/products/{pid}/')
        self.assertEqual(res.status_code, 409)
        self.assertIn('sold', res.data['error'])
        self.assertTrue(Product.objects.filter(pk=pid).exists())
        self.assertEqual(sale.items.count(), 1)

    def test_product_on_a_purchase_is_refused_with_a_reason(self):
        from django.utils import timezone
        from apps.purchases.models import Purchase, PurchaseItem
        from apps.purchases.models import Supplier
        pid = self.create().data['id']
        purchase = Purchase.objects.create(
            vendor=self.shop, number=1, purchase_date=timezone.localdate(),
            supplier=Supplier.objects.create(vendor=self.shop, name='Kariakoo'))
        PurchaseItem.objects.create(purchase=purchase, product_id=pid, quantity=1, unit_cost=1, total_cost=1)
        res = self.client.delete(f'/api/products/{pid}/')
        self.assertEqual(res.status_code, 409)
        self.assertIn('purchase', res.data['error'])
        self.assertTrue(Product.objects.filter(pk=pid).exists())

    def test_archive_takes_it_off_the_lists_and_the_pos_until_restored(self):
        res = self.create(sku='PAN-01')
        pid = res.data['id']
        product = Product.objects.get(pk=pid)

        def listed(**params):
            return [r['id'] for r in self.client.get('/api/products/', params).data['results']]

        def sell():
            return self.client.post('/api/sales/', {
                'subtotal': '25000', 'total': '25000', 'cash_received': '25000',
                'items': [{'product': pid, 'quantity': 1, 'unit_price': '25000'}]}, format='json')

        self.assertEqual(sell().status_code, 201)
        self.assertEqual(self.client.delete(f'/api/products/{pid}/').status_code, 409)
        self.assertEqual(self.client.post(f'/api/products/{pid}/archive/', {}, format='json').status_code, 200)
        self.assertEqual(listed(), [])
        self.assertEqual(listed(is_active='false'), [pid])
        self.assertEqual(self.client.get('/api/products/barcode/', {'code': product.barcode}).status_code, 404)
        self.assertEqual(sell().status_code, 400)
        self.assertEqual(self.client.get('/api/reports/dashboard/').data['total_products'], 0)
        # Editing it doesn't put it back on sale
        self.client.put(f'/api/products/{pid}/', {
            'name': 'Frying pan', 'sku': 'PAN-01', 'price': '25000', 'cost_price': '15000', 'stock': 5,
            'is_active': 'true'}, format='multipart')
        # Its page and its sales history are still there
        self.assertEqual(self.client.get(f'/api/products/{pid}/').data['is_active'], False)
        self.assertEqual(product.sale_items.count(), 1)

        self.assertEqual(self.client.post(f'/api/products/{pid}/restore/', {}, format='json').status_code, 200)
        self.assertEqual(listed(), [pid])
        self.assertEqual(sell().status_code, 201)

    def test_sellers_cannot_archive(self):
        pid = self.create().data['id']
        seller = User.objects.create_user(
            username='sel', email='sel@example.com', password='x', vendor=self.shop, role='seller')
        client = APIClient()
        client.force_authenticate(seller)
        self.assertEqual(client.post(f'/api/products/{pid}/archive/').status_code, 403)


class ImportCategoryTests(TestCase):
    """The Category column is used; categories the shop doesn't have are created once."""

    def setUp(self):
        from apps.categories.models import Category
        self.Category = Category
        self.shop = Vendor.objects.create(name='Shop A')
        self.other_shop = Vendor.objects.create(name='Shop B')
        self.admin = User.objects.create_user(
            username='adm', email='adm@example.com', password='x', vendor=self.shop, role='admin')
        self.client = APIClient()
        self.client.force_authenticate(self.admin)
        self.bowls = Category.objects.create(vendor=self.shop, name='Bowls')
        Category.objects.create(vendor=self.other_shop, name='Cups')

    def sheet(self, rows):
        import io
        from openpyxl import Workbook
        from django.core.files.uploadedfile import SimpleUploadedFile
        wb = Workbook()
        ws = wb.active
        ws.append(['Date', 'Category', 'Product description', 'Units', 'Cost Price', 'Quantity', 'Sales Price'])
        for r in rows:
            ws.append(r)
        buf = io.BytesIO()
        wb.save(buf)
        return SimpleUploadedFile('upload.xlsx', buf.getvalue())

    ROWS = [
        ['08.12.2026', 'CUP', 'Cream cup', 'Pcs', 2500, 26, 5000],
        ['08.12.2026', ' cup ', 'Ice cream cup', 'Pcs', 2500, 4, 5000],
        ['04.12.2026', 'BOWLS', 'White bowl', 'Pcs', 6000, 7, 12000],
        ['04.12.2026', None, 'Green tray', 'Pcs', 3000, 12, 5000],
        ['04.12.2026', 'Broken', 'Bad row', 'Pcs', 3000, 12, None],
    ]

    def test_preview_flags_new_categories_and_writes_nothing(self):
        res = self.client.post('/api/products/import_preview/', {'file': self.sheet(self.ROWS)}, format='multipart')
        self.assertEqual(res.status_code, 200, res.content)
        self.assertEqual(res.data['summary']['new_categories'], ['CUP'])
        by_name = {r['name']: r for r in res.data['rows']}
        self.assertTrue(by_name['Cream cup']['category_is_new'])
        self.assertFalse(by_name['White bowl']['category_is_new'])
        self.assertFalse(by_name['Green tray']['category_is_new'])
        self.assertEqual(self.Category.objects.filter(vendor=self.shop).count(), 1)

    def test_commit_creates_missing_categories_once_and_reuses_existing(self):
        res = self.client.post('/api/products/import_commit/', {'file': self.sheet(self.ROWS)}, format='multipart')
        self.assertEqual(res.status_code, 201, res.content)
        self.assertEqual(res.data['categories_created'], ['CUP'])
        self.assertEqual(
            sorted(self.Category.objects.filter(vendor=self.shop).values_list('name', flat=True)), ['Bowls', 'CUP'])
        cup = self.Category.objects.get(vendor=self.shop, name='CUP')
        products = {p.name: p for p in Product.objects.filter(vendor=self.shop)}
        self.assertEqual(products['Cream cup'].category, cup)
        self.assertEqual(products['Ice cream cup'].category, cup)
        self.assertEqual(products['White bowl'].category, self.bowls)
        self.assertIsNone(products['Green tray'].category)
        self.assertNotIn('Bad row', products)
        self.assertFalse(self.Category.objects.filter(name='Broken').exists())

    def test_same_name_always_creates_a_separate_product(self):
        Product.objects.create(vendor=self.shop, name='Bowl - Green', sku='B1', barcode='B1',
                               price=Decimal('1'), cost_price=Decimal('1'), stock=5, category=self.bowls)
        rows = [
            ['01.12.2026', 'BOWL', 'Bowl - Green', 'Pcs', 4000, 17, 8000],
            ['01.12.2026', 'BOWL', 'Bowl - Green', 'Pcs', 2000, 8, 4000],
        ]
        preview = self.client.post('/api/products/import_preview/', {'file': self.sheet(rows)}, format='multipart')
        self.assertEqual(preview.data['summary']['create'], 2)
        self.assertEqual(preview.data['summary']['error'], 0)
        res = self.client.post('/api/products/import_commit/', {'file': self.sheet(rows)}, format='multipart')
        self.assertEqual(res.status_code, 201, res.content)
        self.assertEqual(res.data['created'], 2)
        greens = Product.objects.filter(vendor=self.shop, name='Bowl - Green').order_by('id')
        self.assertEqual([(p.stock, p.price) for p in greens],
                         [(5, Decimal('1.00')), (17, Decimal('8000.00')), (8, Decimal('4000.00'))])
        self.assertEqual(len({p.barcode for p in greens}), 3)
        self.assertEqual(greens[0].category, self.bowls)  # untouched

    def test_full_text_is_the_name(self):
        rows = [['08.12.2026', 'CUP', 'Cups - Cream', 'Pcs', 2500, 26, 5000]]
        self.client.post('/api/products/import_commit/', {'file': self.sheet(rows)}, format='multipart')
        product = Product.objects.get(vendor=self.shop)
        self.assertEqual((product.name, product.description), ('Cups - Cream', ''))
