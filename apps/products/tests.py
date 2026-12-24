from decimal import Decimal

from django.test import TestCase, TransactionTestCase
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
                   'brand': 'Tefal', 'material': 'Steel'}
        res = self.client.put(f'/api/products/{pid}/', {
            'name': 'Frying pan', 'sku': 'PAN-01', 'price': '25000', 'cost_price': '15000', **details,
        }, format='multipart')
        self.assertEqual(res.status_code, 200, res.content)
        # The edit form is filled from the list, so the list must carry every editable detail
        listed = self.client.get('/api/products/').data
        row = next(r for r in listed['results'] if r['id'] == pid)
        for field in ('length', 'width', 'height', 'weight'):
            self.assertEqual(Decimal(row[field]), Decimal(details[field]))
        for field in ('brand', 'material'):
            self.assertEqual(row[field], details[field])

    def test_usual_supplier_is_linked_listed_and_cleared(self):
        from apps.purchases.models import Supplier
        kariakoo = Supplier.objects.create(vendor=self.shop, name='Kariakoo')
        res = self.create(supplier=kariakoo.id)
        self.assertEqual(res.status_code, 201, res.content)
        pid = res.data['id']
        self.assertEqual(Product.objects.get(pk=pid).supplier, kariakoo)
        row = next(r for r in self.client.get('/api/products/').data['results'] if r['id'] == pid)
        self.assertEqual((row['supplier'], row['supplier_name']), (kariakoo.id, 'Kariakoo'))
        self.assertEqual(self.client.get(f'/api/products/{pid}/').data['supplier_name'], 'Kariakoo')
        # The form sends "" for "no supplier"
        res = self.client.patch(f'/api/products/{pid}/', {'supplier': ''}, format='multipart')
        self.assertEqual(res.status_code, 200, res.content)
        self.assertIsNone(Product.objects.get(pk=pid).supplier)

    def test_supplier_is_optional(self):
        res = self.create()
        self.assertEqual(res.status_code, 201, res.content)
        self.assertIsNone(res.data['supplier'])

    def test_another_shops_supplier_is_refused(self):
        from apps.purchases.models import Supplier
        theirs = Supplier.objects.create(vendor=Vendor.objects.create(name='Shop B'), name='Theirs')
        res = self.create(supplier=theirs.id)
        self.assertEqual(res.status_code, 400)
        self.assertIn('supplier', res.data['error']['field_errors'])

    def test_deleting_a_supplier_keeps_its_products(self):
        from apps.purchases.models import Supplier
        kariakoo = Supplier.objects.create(vendor=self.shop, name='Kariakoo')
        pid = self.create(supplier=kariakoo.id).data['id']
        kariakoo.delete()
        self.assertIsNone(Product.objects.get(pk=pid).supplier)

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

    def test_supplier_column_links_existing_and_creates_missing_ones_once(self):
        import io
        from openpyxl import Workbook
        from django.core.files.uploadedfile import SimpleUploadedFile
        from apps.purchases.models import Supplier
        mohamed = Supplier.objects.create(vendor=self.shop, name='Mohamed Traders', is_active=False)
        Supplier.objects.create(vendor=self.other_shop, name='Kariakoo Wholesale')

        def sheet():
            wb = Workbook()
            ws = wb.active
            ws.append(['Date', 'Supplier', 'Product description', 'Units', 'Cost Price', 'Quantity', 'Sales Price'])
            ws.append(['08.12.2026', 'kariakoo  wholesale', 'Cream cup', 'Pcs', 2500, 26, 5000])
            ws.append(['08.12.2026', 'KARIAKOO WHOLESALE', 'Ice cream cup', 'Pcs', 2500, 4, 5000])
            ws.append(['08.12.2026', 'mohamed traders', 'White bowl', 'Pcs', 6000, 7, 12000])
            ws.append(['08.12.2026', None, 'Green tray', 'Pcs', 3000, 12, 5000])
            buf = io.BytesIO()
            wb.save(buf)
            return SimpleUploadedFile('upload.xlsx', buf.getvalue())

        preview = self.client.post('/api/products/import_preview/', {'file': sheet()}, format='multipart')
        self.assertEqual(preview.status_code, 200, preview.content)
        self.assertEqual(preview.data['summary']['new_suppliers'], ['kariakoo wholesale'])
        by_name = {r['name']: r for r in preview.data['rows']}
        self.assertTrue(by_name['Cream cup']['supplier_is_new'])
        self.assertFalse(by_name['White bowl']['supplier_is_new'])
        self.assertEqual(Supplier.objects.filter(vendor=self.shop).count(), 1)

        res = self.client.post('/api/products/import_commit/', {'file': sheet()}, format='multipart')
        self.assertEqual(res.status_code, 201, res.content)
        self.assertEqual(res.data['suppliers_created'], ['kariakoo wholesale'])
        new = Supplier.objects.get(vendor=self.shop, name='kariakoo wholesale')
        products = {p.name: p for p in Product.objects.filter(vendor=self.shop)}
        self.assertEqual(products['Cream cup'].supplier, new)
        self.assertEqual(products['Ice cream cup'].supplier, new)
        self.assertEqual(products['White bowl'].supplier, mohamed)
        self.assertIsNone(products['Green tray'].supplier)

    def test_prices_are_read_in_the_shops_currency(self):
        from apps.vendors.models import ExchangeRate
        ExchangeRate.objects.create(currency='USD', rate=Decimal('2513'), buying=Decimal('2500'))
        self.shop.currency = 'USD'
        self.shop.save()
        rows = [['08.12.2026', 'Cups', 'Cream cup', 'Pcs', 1.5, 26, 2]]
        self.client.post('/api/products/import_commit/', {'file': self.sheet(rows)}, format='multipart')
        product = Product.objects.get(vendor=self.shop)
        self.assertEqual((product.cost_price, product.price), (3750, 5000))

    def test_template_has_a_supplier_column(self):
        import io
        from openpyxl import load_workbook
        res = self.client.get('/api/products/import_template/')
        header = [c.value for c in load_workbook(io.BytesIO(res.content)).active[1]]
        self.assertIn('Supplier', header)

    def test_full_text_is_the_name(self):
        rows = [['08.12.2026', 'CUP', 'Cups - Cream', 'Pcs', 2500, 26, 5000]]
        self.client.post('/api/products/import_commit/', {'file': self.sheet(rows)}, format='multipart')
        product = Product.objects.get(vendor=self.shop)
        self.assertEqual((product.name, product.description), ('Cups - Cream', ''))


class ProductListCacheTests(TestCase):
    """The POS product list is cached per shop, and anything that changes what it shows clears it at once."""

    URL = '/api/products/?page_size=100&in_stock=true&page=1'

    def setUp(self):
        from django.core.cache import cache
        cache.clear()
        self.shop = Vendor.objects.create(name='Shop A', max_seller_discount=0)
        self.other = Vendor.objects.create(name='Shop B')
        self.seller = User.objects.create_user(username='s', email='s@example.com', password='x', vendor=self.shop, role='seller')
        self.admin = User.objects.create_user(username='a', email='a@example.com', password='x', vendor=self.shop, role='admin')
        self.other_seller = User.objects.create_user(username='o', email='o@example.com', password='x', vendor=self.other, role='seller')
        with self.captureOnCommitCallbacks(execute=True):
            self.pan = Product.objects.create(vendor=self.shop, name='Pan', sku='PAN', price=Decimal('100'), cost_price=Decimal('50'), stock=5)
            Product.objects.create(vendor=self.other, name='Kettle', sku='KET', price=Decimal('80'), cost_price=Decimal('40'), stock=3)

    def get(self, user):
        client = APIClient()
        client.force_authenticate(user)
        res = client.get(self.URL)
        self.assertEqual(res.status_code, 200, res.content)
        return res

    def pan_row(self, res):
        return next(p for p in res.data['results'] if p['id'] == self.pan.id)

    def test_second_load_comes_from_the_cache(self):
        self.assertEqual(self.get(self.seller)['X-Cache'], 'MISS')
        with self.assertNumQueries(0):
            res = self.get(self.seller)
        self.assertEqual(res['X-Cache'], 'HIT')

    def test_shops_never_see_each_other(self):
        self.get(self.seller)
        names = [p['name'] for p in self.get(self.other_seller).data['results']]
        self.assertEqual(names, ['Kettle'])

    def test_a_sale_shows_the_new_stock_straight_away(self):
        self.get(self.seller)
        client = APIClient()
        client.force_authenticate(self.seller)
        with self.captureOnCommitCallbacks(execute=True):
            res = client.post('/api/sales/', {
                'subtotal': '200', 'tax': '0', 'discount': '0', 'total': '200', 'cash_received': '200',
                'items': [{'product': self.pan.id, 'quantity': 2, 'unit_price': '100'}],
            }, format='json')
        self.assertEqual(res.status_code, 201, res.content)
        after = self.get(self.seller)
        self.assertEqual(after['X-Cache'], 'MISS')
        self.assertEqual(self.pan_row(after)['stock'], 3)

    def test_price_photo_and_offer_changes_show_straight_away(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        from apps.offers.models import Offer
        from .models import ProductImage
        import io, shutil, tempfile
        from PIL import Image
        from django.test import override_settings

        self.get(self.seller)
        with self.captureOnCommitCallbacks(execute=True):
            self.pan.price = Decimal('120')
            self.pan.save()
        self.assertEqual(Decimal(str(self.pan_row(self.get(self.seller))['price'])), Decimal('120'))

        media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, media, ignore_errors=True)
        buf = io.BytesIO()
        Image.new('RGB', (4, 4)).save(buf, 'PNG')
        with override_settings(MEDIA_ROOT=media), self.captureOnCommitCallbacks(execute=True):
            ProductImage.objects.create(product=self.pan, image=SimpleUploadedFile('p.png', buf.getvalue()), is_primary=True)
        self.assertIsNotNone(self.pan_row(self.get(self.seller))['primary_image'])

        with self.captureOnCommitCallbacks(execute=True):
            Offer.objects.create(vendor=self.shop, product=self.pan, kind='percent', value=Decimal('10'))
        self.assertIsNotNone(self.pan_row(self.get(self.seller))['offer'])

    def test_renaming_or_deleting_a_supplier_shows_straight_away(self):
        from apps.purchases.models import Supplier
        with self.captureOnCommitCallbacks(execute=True):
            supplier = Supplier.objects.create(vendor=self.shop, name='Kariakoo')
            Product.objects.filter(pk=self.pan.pk).update(supplier=supplier)
        self.assertEqual(self.pan_row(self.get(self.seller))['supplier_name'], 'Kariakoo')
        with self.captureOnCommitCallbacks(execute=True):
            supplier.name = 'Kariakoo Wholesale'
            supplier.save()
        self.assertEqual(self.pan_row(self.get(self.seller))['supplier_name'], 'Kariakoo Wholesale')
        with self.captureOnCommitCallbacks(execute=True):
            supplier.delete()
        self.assertIsNone(self.pan_row(self.get(self.seller))['supplier_name'])

    def test_one_query_for_all_the_photos(self):
        for i in range(5):
            Product.objects.create(vendor=self.shop, name=f'Cup {i}', sku=f'CUP{i}', price=Decimal('10'), cost_price=Decimal('5'), stock=1)
        from django.core.cache import cache
        cache.clear()
        client = APIClient()
        client.force_authenticate(self.seller)
        client.get(self.URL)  # warms up the auth lookups
        cache.clear()
        # Count, products, and one query for every product's images
        with self.assertNumQueries(3):
            client.get(self.URL)


class StablePagesTests(TestCase):
    """Products that tie on the sort field still come out once each, across every page."""

    def test_same_created_at_never_repeats_or_drops_a_product(self):
        from django.utils import timezone
        shop = Vendor.objects.create(name='Shop T')
        seller = User.objects.create_user(username='t', email='t@example.com', password='x', vendor=shop, role='seller')
        for i in range(250):
            Product.objects.create(vendor=shop, name=f'Item {i}', sku=f'IT{i}', price=Decimal('10'), cost_price=Decimal('5'), stock=1)
        # As after an import: every product created in the same instant
        Product.objects.filter(vendor=shop).update(created_at=timezone.now())
        client = APIClient()
        client.force_authenticate(seller)
        ids = []
        for page in (1, 2, 3):
            ids += [p['id'] for p in client.get(f'/api/products/?page_size=100&in_stock=true&page={page}').data['results']]
        self.assertEqual(len(ids), 250)
        self.assertEqual(len(set(ids)), 250)


class SupplierLinkMigrationTests(TransactionTestCase):
    """0007 turns the old free-text supplier into a link, keeping what was typed."""

    before = [('products', '0006_require_vendor'), ('purchases', '0002_supplier_optional')]
    after = [('products', '0007_product_supplier_link')]

    def test_text_is_matched_by_name_or_becomes_a_new_supplier(self):
        from django.db import connection
        from django.db.migrations.executor import MigrationExecutor
        executor = MigrationExecutor(connection)
        executor.migrate(self.before)
        old = executor.loader.project_state(self.before).apps
        Supplier_, Product_ = old.get_model('purchases', 'Supplier'), old.get_model('products', 'Product')
        # Shops come from the current model: vendors' own later migrations stay applied
        shop, other = Vendor.objects.create(name='A'), Vendor.objects.create(name='B')
        existing = Supplier_.objects.create(vendor_id=shop.pk, name='Kariakoo Wholesale')
        Supplier_.objects.create(vendor_id=other.pk, name='Mohamed')

        def product(vendor, sku, text):
            return Product_.objects.create(vendor_id=vendor.pk, name=sku, sku=sku, barcode=sku, price=1, cost_price=1,
                                           supplier=text).pk
        typed_existing = product(shop, 'P1', ' kariakoo   WHOLESALE ')
        typed_new_1 = product(shop, 'P2', 'Mohamed')
        typed_new_2 = product(shop, 'P3', 'mohamed')
        blank = product(shop, 'P4', '')

        executor = MigrationExecutor(connection)
        executor.loader.build_graph()
        executor.migrate(self.after)
        new = executor.loader.project_state(self.after).apps
        Product2, Supplier2 = new.get_model('products', 'Product'), new.get_model('purchases', 'Supplier')

        self.assertEqual(Product2.objects.get(pk=typed_existing).supplier_id, existing.pk)
        created = Supplier2.objects.get(vendor_id=shop.pk, name='Mohamed')  # not shop B's Mohamed
        self.assertEqual(Product2.objects.get(pk=typed_new_1).supplier_id, created.pk)
        self.assertEqual(Product2.objects.get(pk=typed_new_2).supplier_id, created.pk)
        self.assertIsNone(Product2.objects.get(pk=blank).supplier_id)
        self.assertEqual(Supplier2.objects.filter(vendor_id=shop.pk).count(), 2)

        # Back to the latest schema for the tests that follow
        executor = MigrationExecutor(connection)
        executor.loader.build_graph()
        executor.migrate(executor.loader.graph.leaf_nodes())
