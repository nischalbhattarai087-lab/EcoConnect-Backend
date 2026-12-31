from django.contrib.auth import get_user_model
from rest_framework import status
from rest_framework.test import APITestCase

User = get_user_model()


class ItemApiTests(APITestCase):
    items_url = '/api/items/'

    def setUp(self):
        self.user = User.objects.create_user(
            username='owner',
            email='owner@example.com',
            password='strong-pass-123',
        )

    def item_data(self):
        return {
            'title': 'Reusable bottle',
            'description': 'Clean and usable',
            'price': '250.00',
            'listing_type': 'sell',
        }

    def test_create_item_logged_in(self):
        login = self.client.post('/api/auth/login/', {
            'email': 'owner@example.com',
            'password': 'strong-pass-123',
        }, format='json')
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {login.data['access']}"
        )
        response = self.client.post(self.items_url, self.item_data(), format='json')
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data['owner'], self.user.id)

    def test_create_item_anonymous(self):
        response = self.client.post(self.items_url, self.item_data(), format='json')
        self.assertIn(
            response.status_code,
            (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN),
        )
