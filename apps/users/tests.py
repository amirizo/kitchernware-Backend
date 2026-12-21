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

    def reset(self, username, password='Kitchen-2026!'):
        member = User.objects.get(username=username)
        return self.client.post(f'/api/users/{member.id}/reset_password/', {'new_password': password}, format='json')

    def test_admin_resets_a_sellers_password(self):
        self.assertEqual(self.reset('asha').status_code, 200)
        self.assertTrue(User.objects.get(username='asha').check_password('Kitchen-2026!'))
        # The seller can sign in with it
        res = APIClient().post('/api/auth/login/', {'email': 'asha@example.com', 'password': 'Kitchen-2026!'}, format='json')
        self.assertEqual(res.status_code, 200)

    def test_reset_password_is_checked_and_limited(self):
        res = self.reset('asha', '123')  # too short and all digits
        self.assertEqual(res.status_code, 400)
        self.assertIn('new_password', res.data)
        self.assertTrue(User.objects.get(username='asha').check_password('x'))
        # Not another shop's member, not yourself, not by a seller
        self.assertEqual(self.reset('stranger').status_code, 404)
        self.assertEqual(self.reset('boss').status_code, 400)
        seller = APIClient()
        seller.force_authenticate(User.objects.get(username='asha'))
        juma = User.objects.get(username='juma')
        res = seller.post(f'/api/users/{juma.id}/reset_password/', {'new_password': 'Kitchen-2026!'}, format='json')
        self.assertEqual(res.status_code, 403)
        self.assertTrue(User.objects.get(username='juma').check_password('x'))

    def test_category_status_filter(self):
        from apps.categories.models import Category
        shop = Vendor.objects.get(name='Shop A')
        Category.objects.create(vendor=shop, name='Pans')
        Category.objects.create(vendor=shop, name='Old', is_active=False)
        for value, name in (('true', 'Pans'), ('false', 'Old')):
            rows = self.client.get('/api/categories/', {'is_active': value}).data['results']
            self.assertEqual([r['name'] for r in rows], [name])
