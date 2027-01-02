import shutil
import tempfile
from io import BytesIO
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from PIL import Image
from rest_framework import status
from rest_framework.test import APITestCase

from .models import Category, Item, ItemImage

User = get_user_model()


def photo(name='photo.jpg', size=(40, 30), **save_options):
    buffer = BytesIO()
    Image.new('RGB', size, 'green').save(buffer, format='JPEG', **save_options)
    return SimpleUploadedFile(name, buffer.getvalue(), content_type='image/jpeg')


class ItemTestCase(APITestCase):
    items_url = '/api/items/'

    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(
            username='owner@example.com', email='owner@example.com',
            password='strong-pass-123', first_name='Asha',
        )
        cls.other = User.objects.create_user(
            username='other@example.com', email='other@example.com',
            password='strong-pass-123',
        )
        cls.category = Category.objects.get(name='Kitchen')

    def item_data(self, **changes):
        return {
            'title': 'Reusable bottle',
            'description': 'Clean and usable',
            'price': '250.00',
            'listing_type': 'sell',
            'category': self.category.id,
            'condition': 'good',
            'location': 'Kathmandu',
            **changes,
        }

    def make_item(self, **changes):
        return Item.objects.create(**{
            'owner': self.user, 'title': 'Lamp', 'price': '100.00',
            'listing_type': 'sell', 'category': self.category,
            'condition': 'good', **changes,
        })

    def get_code(self, pk, user=None):
        """The requester opens the QR code."""
        self.client.force_authenticate(user or self.other)
        return self.client.post(f'/api/requests/{pk}/qr/')

    def scan(self, pk, user=None, code=None):
        """The requester shows the QR code and the owner scans it."""
        if code is None:
            code = self.get_code(pk).data.get('code', 'NO-CODE')
        self.client.force_authenticate(user or self.user)
        return self.client.post(
            f'/api/requests/{pk}/handover/', {'code': code}, format='json'
        )


class ItemApiTests(ItemTestCase):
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
        self.assertEqual(response.data['category_name'], 'Kitchen')
        self.assertEqual(response.data['location'], 'Kathmandu')
        self.assertEqual(response.data['status'], 'available')
        self.assertEqual(response.data['images'], [])

    def test_create_item_anonymous(self):
        response = self.client.post(self.items_url, self.item_data(), format='json')
        self.assertIn(
            response.status_code,
            (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN),
        )

    def test_owner_name_never_shows_email(self):
        self.make_item()
        self.make_item(owner=self.other)
        response = self.client.get(self.items_url)
        self.assertEqual(
            {item['owner_name'] for item in response.data['results']},
            {'Asha', 'EcoConnect user'},
        )
        self.assertNotContains(response, '@example.com')

    def test_guest_can_list_categories(self):
        response = self.client.get('/api/categories/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn('Books', [category['name'] for category in response.data])

    def test_category_and_condition_are_checked(self):
        self.client.force_authenticate(self.user)
        for field, value in (('category', 99999), ('category', None),
                             ('condition', 'broken'), ('condition', '')):
            with self.subTest(field=field, value=value):
                response = self.client.post(
                    self.items_url, self.item_data(**{field: value}), format='json'
                )
                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
                self.assertIn(field, response.data)

    def test_price_rules(self):
        self.client.force_authenticate(self.user)
        cases = [
            ('sell', '10.00', 201), ('sell', None, 400), ('sell', '0', 400),
            ('sell', '-5', 400), ('donate', None, 201), ('donate', '10.00', 400),
            ('borrow', None, 201), ('borrow', '10.00', 201), ('exchange', None, 201),
        ]
        for listing_type, price, expected in cases:
            with self.subTest(listing_type=listing_type, price=price):
                response = self.client.post(
                    self.items_url,
                    self.item_data(listing_type=listing_type, price=price),
                    format='json',
                )
                self.assertEqual(response.status_code, expected, response.data)

    def test_changing_type_follows_price_rules(self):
        self.client.force_authenticate(self.user)
        item = self.make_item()
        url = f'{self.items_url}{item.id}/'
        response = self.client.patch(url, {'listing_type': 'donate'}, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIsNone(response.data['price'])
        response = self.client.patch(url, {'listing_type': 'sell'}, format='json')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_old_item_without_price_can_change_status(self):
        self.client.force_authenticate(self.user)
        item = self.make_item(price=None, category=None, condition='')
        response = self.client.patch(
            f'{self.items_url}{item.id}/', {'status': 'reserved'}, format='json'
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIsNone(response.data['category_name'])

    def test_only_owner_can_edit_or_delete(self):
        item = self.make_item()
        url = f'{self.items_url}{item.id}/'
        self.client.force_authenticate(self.other)
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertEqual(
            self.client.patch(url, {'title': 'Stolen'}, format='json').status_code, 403
        )
        self.assertEqual(
            self.client.put(url, self.item_data(), format='json').status_code, 403
        )
        self.assertEqual(self.client.delete(url).status_code, 403)
        item.refresh_from_db()
        self.assertEqual(item.title, 'Lamp')

        self.client.force_authenticate(self.user)
        response = self.client.patch(
            url, {'title': 'Desk lamp', 'owner': self.other.id}, format='json'
        )
        self.assertEqual(response.data['title'], 'Desk lamp')
        self.assertEqual(response.data['owner'], self.user.id)
        self.assertEqual(self.client.delete(url).status_code, 204)

    def test_mine_and_completed_items(self):
        done = self.make_item(status='completed')
        self.make_item(owner=self.other)
        self.assertEqual(self.client.get(f'{self.items_url}mine/').status_code, 401)
        self.client.force_authenticate(self.user)
        mine = self.client.get(f'{self.items_url}mine/')
        self.assertEqual([item['id'] for item in mine.data], [done.id])
        feed = self.client.get(self.items_url)
        self.assertNotIn(done.id, [item['id'] for item in feed.data['results']])


class ItemSearchTests(ItemTestCase):
    def titles(self, **params):
        response = self.client.get(self.items_url, params)
        self.assertEqual(response.status_code, 200, response.data)
        return [item['title'] for item in response.data['results']]

    def test_search_looks_in_title_and_description(self):
        self.make_item(title='Desk Lamp', description='Bright light')
        self.make_item(title='Chair', description='Goes with a desk')
        self.make_item(title='Kettle')
        self.assertCountEqual(self.titles(search='DESK'), ['Desk Lamp', 'Chair'])
        self.assertEqual(self.titles(search='bright desk'), ['Desk Lamp'])
        self.assertEqual(self.titles(search='100%'), [])
        self.assertEqual(len(self.titles(search='  ')), 3)

    def test_filters_work_alone_and_together(self):
        books = Category.objects.get(name='Books')
        self.make_item(title='Novel', category=books, location='Patan, Lalitpur', price='200')
        self.make_item(title='Atlas', category=books, condition='new', price='900')
        self.make_item(title='Cups', listing_type='donate', price=None)
        self.assertCountEqual(self.titles(category=books.id), ['Novel', 'Atlas'])
        self.assertEqual(self.titles(condition='new'), ['Atlas'])
        self.assertEqual(self.titles(listing_type='donate'), ['Cups'])
        self.assertEqual(self.titles(location='patan'), ['Novel'])
        self.assertEqual(self.titles(min_price=200, max_price=899.99), ['Novel'])
        self.assertEqual(self.titles(category=books.id, min_price=500), ['Atlas'])
        self.assertEqual(self.titles(category=books.id, listing_type='donate'), [])

    def test_sorting_puts_items_without_price_last(self):
        self.make_item(title='Mid', price='50')
        self.make_item(title='Free', listing_type='donate', price=None)
        self.make_item(title='Low', price='9')
        self.make_item(title='High', price='100')
        self.assertEqual(self.titles(), ['High', 'Low', 'Free', 'Mid'])
        self.assertEqual(self.titles(sort='price_low'), ['Low', 'Mid', 'High', 'Free'])
        self.assertEqual(self.titles(sort='price_high'), ['High', 'Mid', 'Low', 'Free'])

    def test_pages_show_every_item_once(self):
        for number in range(45):
            self.make_item(title=f'Item {number}')
        self.make_item(title='Finished', status='completed')
        first = self.client.get(self.items_url, {'sort': 'price_low'}).data
        self.assertEqual(first['count'], 45)
        self.assertIn('page=2', first['next'])
        pages = [self.titles(sort='price_low', page=page) for page in (1, 2, 3)]
        self.assertEqual([len(page) for page in pages], [20, 20, 5])
        self.assertEqual(len(set(sum(pages, []))), 45)
        self.assertEqual(self.client.get(self.items_url, {'page': 4}).status_code, 404)

    def test_wrong_values_are_rejected(self):
        for params in (
            {'listing_type': 'rent'}, {'condition': 'broken'}, {'category': 99999},
            {'category': 'abc'}, {'min_price': 'cheap'}, {'max_price': -1},
            {'min_price': 10, 'max_price': 5}, {'sort': 'owner'}, {'search': 'a' * 101},
            {'search': 'a\x00b'},
        ):
            with self.subTest(params):
                response = self.client.get(self.items_url, params)
                self.assertEqual(response.status_code, 400)


class ItemImageTests(ItemTestCase):
    def setUp(self):
        super().setUp()
        self.media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.media, ignore_errors=True)
        settings_override = override_settings(MEDIA_ROOT=self.media)
        settings_override.enable()
        self.addCleanup(settings_override.disable)
        self.item = self.make_item()
        self.url = f'{self.items_url}{self.item.id}/images/'
        self.client.force_authenticate(self.user)

    def upload(self, *photos):
        return self.client.post(self.url, {'images': list(photos)}, format='multipart')

    def files(self):
        return [path for path in Path(self.media).rglob('*') if path.is_file()]

    def test_upload_and_delete_photo(self):
        response = self.upload(photo(), photo())
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.assertEqual(len(response.data), 2)
        self.assertTrue(response.data[0]['image'].startswith('http://testserver/media/items/'))
        self.assertEqual(len(self.files()), 2)

        with self.captureOnCommitCallbacks(execute=True):
            deleted = self.client.delete(f"{self.url}{response.data[0]['id']}/")
        self.assertEqual(deleted.status_code, status.HTTP_204_NO_CONTENT)
        self.assertEqual(len(self.files()), 1)

        with self.captureOnCommitCallbacks(execute=True):
            self.client.delete(f'{self.items_url}{self.item.id}/')
        self.assertEqual(self.files(), [])

    def test_photo_is_resized_and_location_removed(self):
        exif = Image.Exif()
        exif.get_ifd(0x8825)[1] = 'N'
        exif[0x010F] = 'PhoneMaker'
        self.assertEqual(self.upload(photo(size=(2000, 1000), exif=exif)).status_code, 201)
        with Image.open(self.files()[0]) as saved:
            self.assertEqual(saved.size, (1600, 800))
            self.assertEqual(len(saved.getexif()), 0)

    def test_photo_limit(self):
        self.assertEqual(self.upload(*[photo() for _ in range(6)]).status_code, 400)
        self.assertEqual(self.upload(*[photo() for _ in range(4)]).status_code, 201)
        self.assertEqual(self.upload(photo(), photo()).status_code, 400)
        self.assertEqual(ItemImage.objects.count(), 4)

    def test_bad_files_rejected(self):
        whole = photo(size=(400, 400)).read()
        bad_files = [
            SimpleUploadedFile('a.jpg', b'not a photo', content_type='image/jpeg'),
            SimpleUploadedFile('b.jpg', whole[:len(whole) // 2], content_type='image/jpeg'),
            SimpleUploadedFile('c.jpg', whole + b'0' * (5 * 1024 * 1024), content_type='image/jpeg'),
        ]
        for bad in bad_files:
            with self.subTest(name=bad.name):
                self.assertEqual(self.upload(bad).status_code, 400)
        self.assertEqual(self.upload().status_code, 400)
        self.assertEqual(self.files(), [])

    def test_only_owner_can_change_photos(self):
        image_id = self.upload(photo()).data[0]['id']
        self.client.force_authenticate(self.other)
        self.assertEqual(self.upload(photo()).status_code, 403)
        self.assertEqual(self.client.delete(f'{self.url}{image_id}/').status_code, 403)
        # A photo cannot be reached through a different item either.
        theirs = self.make_item(owner=self.other)
        response = self.client.delete(f'{self.items_url}{theirs.id}/images/{image_id}/')
        self.assertEqual(response.status_code, 404)
        self.assertEqual(ItemImage.objects.count(), 1)
