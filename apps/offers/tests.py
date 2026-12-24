from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.products.models import Product
from apps.sales.models import Sale
from apps.users.models import User
from apps.vendors.models import Vendor

from .models import Offer


class OfferFixture(TestCase):
    def setUp(self):
        self.shop = Vendor.objects.create(name='Shop A', max_seller_discount=10)
        self.other = Vendor.objects.create(name='Shop B')
        self.admin = self.user('admin', self.shop)
        self.seller = self.user('seller', self.shop)
        self.pan = self.product('Pan', '1000')
        self.cup = self.product('Cup', '500')

    def user(self, role, shop):
        user = User.objects.create_user(
            username=f'{role}{shop.id}', email=f'{role}{shop.id}@example.com', password='x', vendor=shop, role=role)
        user.client = APIClient()
        user.client.force_authenticate(user)
        return user

    def product(self, name, price, shop=None):
        return Product.objects.create(
            vendor=shop or self.shop, name=name, sku=name, price=Decimal(price), cost_price=Decimal('100'), stock=50)

    def offer(self, product=None, **fields):
        return Offer.objects.create(
            vendor=self.shop, product=product or self.pan, **{'kind': 'bxgy', 'buy': 2, 'get': 1, **fields})

    def sell(self, items, total, discount='0', user=None):
        return (user or self.seller).client.post('/api/sales/', {
            'subtotal': total, 'discount': discount, 'total': total, 'cash_received': '100000',
            'items': [{'product': p.id, 'quantity': q, 'unit_price': str(p.price)} for p, q in items],
        }, format='json')


class OfferMathTests(OfferFixture):
    def test_buy_two_get_one_free(self):
        offer = self.offer()
        free = {q: int(offer.discount_for(Decimal('1000'), q) / 1000) for q in range(1, 8)}
        self.assertEqual(free, {1: 0, 2: 0, 3: 1, 4: 1, 5: 1, 6: 2, 7: 2})

    def test_buy_one_get_two_free(self):
        offer = self.offer(buy=1, get=2)
        free = {q: int(offer.discount_for(Decimal('1000'), q) / 1000) for q in range(1, 6)}
        self.assertEqual(free, {1: 0, 2: 1, 3: 2, 4: 2, 5: 3})

    def test_percent_and_amount(self):
        percent = self.offer(kind='percent', value=Decimal('15'))
        self.assertEqual(percent.discount_for(Decimal('333'), 1), Decimal('49'))  # whole shillings
        amount = self.offer(product=self.cup, kind='amount', value=Decimal('200'))
        self.assertEqual(amount.discount_for(Decimal('500'), 3), Decimal('600'))
        self.assertEqual(amount.discount_for(Decimal('150'), 2), Decimal('300'))  # never below zero


class OfferSaleTests(OfferFixture):
    def test_offer_is_applied_and_recorded(self):
        self.offer()
        res = self.sell([(self.pan, 3), (self.cup, 1)], '2500')
        self.assertEqual(res.status_code, 201, res.content)
        sale = Sale.objects.get()
        self.assertEqual((sale.subtotal, sale.discount, sale.total), (Decimal('3500'), Decimal('1000'), Decimal('2500')))
        line = sale.items.get(product=self.pan)
        self.assertEqual((line.offer_label, line.offer_discount, line.total_price),
                         ('Buy 2 get 1 free', Decimal('1000'), Decimal('2000')))
        self.assertEqual(sale.items.get(product=self.cup).offer_label, '')
        self.pan.refresh_from_db()
        self.assertEqual(self.pan.stock, 47)  # the free one leaves the shelf too
        # Removing the offer leaves the sale alone
        Offer.objects.all().delete()
        line.refresh_from_db()
        self.assertEqual(line.offer_label, 'Buy 2 get 1 free')

    def test_offers_do_not_use_up_the_sellers_limit(self):
        self.offer()
        # 3000 - 1000 offer = 2000; the seller may take 10% of that
        self.assertEqual(self.sell([(self.pan, 3)], '1799', discount='201').status_code, 400)
        res = self.sell([(self.pan, 3)], '1800', discount='200')
        self.assertEqual(res.status_code, 201, res.content)
        self.assertEqual(Sale.objects.get().items.get().total_price, Decimal('1800'))

    def test_till_with_an_outdated_total_is_refused(self):
        self.offer()
        res = self.sell([(self.pan, 3)], '3000')
        self.assertEqual(res.status_code, 400)
        self.assertEqual(Sale.objects.count(), 0)

    def test_only_running_offers_apply(self):
        today = timezone.localdate()
        offer = self.offer(starts_on=today + timedelta(days=1))
        self.assertEqual(self.sell([(self.pan, 3)], '3000').status_code, 201)
        offer.starts_on, offer.ends_on = today - timedelta(days=5), today - timedelta(days=1)
        offer.save()
        self.assertEqual(self.sell([(self.pan, 3)], '3000').status_code, 201)
        offer.ends_on = today  # the last day counts
        offer.save()
        self.assertEqual(self.sell([(self.pan, 3)], '2000').status_code, 201)


class OfferApiTests(OfferFixture):
    def create(self, user=None, **fields):
        return (user or self.admin).client.post('/api/offers/', {
            'name': 'Christmas sale', 'products': [self.pan.id, self.cup.id], 'kind': 'bxgy', 'buy': 2, 'get': 1, **fields}, format='json')

    def test_create_for_several_products_and_show_on_them(self):
        res = self.create()
        self.assertEqual(res.status_code, 201, res.content)
        self.assertEqual(Offer.objects.filter(vendor=self.shop).count(), 2)
        rows = self.seller.client.get('/api/products/').data['results']
        self.assertEqual({r['offer']['label'] for r in rows}, {'Buy 2 get 1 free'})
        one = self.seller.client.get(f'/api/products/{self.pan.id}/').data
        self.assertEqual(one['offer']['buy'], 2)

    def test_edit_and_delete(self):
        self.create()
        pk = Offer.objects.get(product=self.pan).pk
        res = self.admin.client.put(f'/api/offers/{pk}/', {'name': 'New year', 'kind': 'percent', 'value': '10', 'ends_on': None}, format='json')
        self.assertEqual(res.status_code, 200, res.content)
        self.assertEqual((res.data['label'], res.data['buy']), ('10% off', None))
        self.assertEqual(self.admin.client.delete(f'/api/offers/{pk}/').status_code, 204)

    def test_bulk_delete_stays_inside_the_shop(self):
        self.create()
        theirs = Offer.objects.create(
            vendor=self.other, product=self.product('Pot', '900', shop=self.other), kind='bxgy', buy=2, get=1)
        url, ids = '/api/offers/bulk_delete/', list(Offer.objects.values_list('pk', flat=True))
        self.assertEqual(self.seller.client.post(url, {'ids': ids}, format='json').status_code, 403)
        for bad in ([], ['x'], None, 'abc'):
            self.assertEqual(self.admin.client.post(url, {'ids': bad}, format='json').status_code, 400)
        res = self.admin.client.post(url, {'ids': ids}, format='json')
        self.assertEqual((res.status_code, res.data), (200, {'deleted': 2}))
        self.assertEqual(list(Offer.objects.all()), [theirs])
        self.assertEqual(Product.objects.count(), 3)  # only the offers go

    def test_one_offer_per_product_but_ended_ones_are_replaced(self):
        self.assertEqual(self.create().status_code, 201)
        self.assertEqual(self.create().status_code, 400)
        past = timezone.localdate() - timedelta(days=3)
        Offer.objects.update(starts_on=past, ends_on=past)
        self.assertEqual(self.create().status_code, 201)
        self.assertEqual(Offer.objects.count(), 2)

    def test_bad_values_are_refused(self):
        today = timezone.localdate()
        for fields in (
            {'buy': 0}, {'get': None}, {'products': []},
            {'name': ''}, {'name': '  '}, {'name': None},
            {'kind': 'percent', 'value': '100'}, {'kind': 'percent', 'value': '12.5'}, {'kind': 'percent', 'value': '0'}, {'kind': 'percent'},
            {'kind': 'amount', 'value': '500'},  # the cup sells for 500
            {'starts_on': str(today), 'ends_on': str(today - timedelta(days=1))},
        ):
            self.assertEqual(self.create(**fields).status_code, 400, fields)
        self.assertEqual(Offer.objects.count(), 0)

    def test_sellers_and_other_shops_are_kept_out(self):
        self.assertEqual(self.create(user=self.seller).status_code, 403)
        outsider = self.user('admin', self.other)
        self.assertEqual(self.create(user=outsider).status_code, 400)
        offer = self.offer()
        self.assertEqual(outsider.client.get('/api/offers/').data['count'], 0)
        self.assertEqual(outsider.client.delete(f'/api/offers/{offer.pk}/').status_code, 404)
