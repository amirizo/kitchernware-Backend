from django.test import TestCase
from rest_framework.test import APIClient

from apps.users.models import User
from apps.vendors.models import Vendor


class TeamListFilterTests(TestCase):
    """The team page's role, status and search filters."""

    def setUp(self):
        shop, other = Vendor.objects.create(name='Shop A'), Vendor.objects.create(name='Shop B')

        def user(name, role, vendor=shop, **extra):
            return User.objects.create_user(
                username=name, email=f'{name}@example.com', password='x', vendor=vendor, role=role, **extra)

        admin = user('boss', 'admin')
        user('asha', 'seller', first_name='Asha')
        user('juma', 'seller', is_active=False)
        user('stranger', 'seller', vendor=other)
        self.client = APIClient()
        self.client.force_authenticate(admin)

    def names(self, **params):
        res = self.client.get('/api/users/', params)
        self.assertEqual(res.status_code, 200)
        return sorted(r['username'] for r in res.data['results'])

    def test_filters(self):
        self.assertEqual(self.names(), ['asha', 'boss', 'juma'])
        self.assertEqual(self.names(role='seller'), ['asha', 'juma'])
        self.assertEqual(self.names(role='admin'), ['boss'])
        self.assertEqual(self.names(is_active='true'), ['asha', 'boss'])
        self.assertEqual(self.names(is_active='false'), ['juma'])
        self.assertEqual(self.names(role='seller', is_active='true'), ['asha'])
        self.assertEqual(self.names(search='ash'), ['asha'])
        # What the page asks for
        self.assertEqual(self.names(role='seller', ordering='-date_joined', page_size=20), ['asha', 'juma'])

    def test_category_status_filter(self):
        from apps.categories.models import Category
        shop = Vendor.objects.get(name='Shop A')
        Category.objects.create(vendor=shop, name='Pans')
        Category.objects.create(vendor=shop, name='Old', is_active=False)
        for value, name in (('true', 'Pans'), ('false', 'Old')):
            rows = self.client.get('/api/categories/', {'is_active': value}).data['results']
            self.assertEqual([r['name'] for r in rows], [name])
