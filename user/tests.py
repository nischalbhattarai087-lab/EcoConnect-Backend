from django.contrib.auth import get_user_model
from rest_framework import status
from rest_framework.test import APITestCase

User = get_user_model()


class UserApiTests(APITestCase):
    register_url = '/api/auth/register/'
    login_url = '/api/auth/login/'
    refresh_url = '/api/auth/refresh/'
    me_url = '/api/auth/me/'

    def register_user(self, username='student', email='student@example.com'):
        return self.client.post(self.register_url, {
            'username': username,
            'first_name': 'Eco Student',
            'email': email,
            'password': 'strong-pass-123',
            'phone': '9800000000',
            'location': 'Kathmandu',
        }, format='json')

    def login_user(self, username='student', password='strong-pass-123'):
        return self.client.post(self.login_url, {
            'username': username,
            'password': password,
        }, format='json')

    def authenticate(self, response):
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {response.data['access']}"
        )

    def test_register(self):
        response = self.register_user()
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(User.objects.count(), 1)

    def test_duplicate_username(self):
        self.register_user()
        response = self.register_user(username='student', email='other@example.com')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_duplicate_email(self):
        self.register_user()
        response = self.register_user(username='another', email='student@example.com')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_login(self):
        self.register_user()
        response = self.login_user()
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn('access', response.data)
        self.assertIn('refresh', response.data)

    def test_wrong_password(self):
        self.register_user()
        response = self.login_user(password='wrong-password')
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_me(self):
        self.register_user()
        login = self.login_user()
        self.authenticate(login)
        response = self.client.get(self.me_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['email'], 'student@example.com')
        self.assertEqual(response.data['phone'], '9800000000')
        self.assertEqual(response.data['location'], 'Kathmandu')
        self.assertEqual(response.data['role'], 'user')

    def test_patch_me(self):
        self.register_user()
        login = self.login_user()
        self.authenticate(login)
        response = self.client.patch(self.me_url, {
            'first_name': 'Updated Name',
            'phone': '9811111111',
            'location': 'Pokhara',
        }, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['first_name'], 'Updated Name')
        self.assertEqual(response.data['phone'], '9811111111')
        self.assertEqual(response.data['location'], 'Pokhara')

    def test_refresh(self):
        self.register_user()
        login = self.login_user()
        response = self.client.post(self.refresh_url, {
            'refresh': login.data['refresh'],
        }, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn('access', response.data)
