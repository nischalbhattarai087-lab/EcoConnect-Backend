from django.contrib.auth import get_user_model

from items.models import Category
from items.tests import ItemTestCase

from .models import Wish
from .views import MAX_WISHES

User = get_user_model()
URL = '/api/wishlist/'


class WishlistTests(ItemTestCase):
    """self.other is looking for things, self.user lists them."""

    def setUp(self):
        self.client.force_authenticate(self.other)

    def add(self, **wish):
        return self.client.post(URL, wish, format='json')

    def first(self):
        return self.client.get(URL).data[0]

    def titles(self, pk):
        return [item['title'] for item in self.client.get(f'{URL}{pk}/matches/').data['results']]

    def new(self):
        return self.client.get(f'{URL}new/').data['new_count']

    def test_user_is_told_about_a_new_item_until_it_is_seen(self):
        self.make_item(title='Old desk lamp')
        wish = self.add(search='  desk   LAMP ')
        self.assertEqual(wish.status_code, 201)
        self.assertEqual(wish.data['search'], 'desk LAMP')
        # What was there already is a match, but not news.
        self.assertEqual((wish.data['match_count'], wish.data['new_count']), (1, 0))

        self.client.force_authenticate(self.user)
        self.client.post('/api/items/', self.item_data(title='Lamp for a desk'), format='json')
        self.client.post('/api/items/', self.item_data(title='Chair'), format='json')
        self.client.force_authenticate(self.other)
        self.assertEqual((self.first()['match_count'], self.first()['new_count']), (2, 1))
        self.assertEqual(self.new(), 1)
        pk = wish.data['id']
        self.assertEqual(self.titles(pk), ['Lamp for a desk', 'Old desk lamp'])
        # Only looking at the list changes nothing.
        self.assertEqual(self.new(), 1)

        newest = self.client.get(f'{URL}{pk}/matches/').data['results'][0]['id']
        for up_to in (newest, 1):
            seen = self.client.post(f'{URL}{pk}/seen/', {'up_to': up_to}, format='json')
            self.assertEqual(seen.status_code, 204)
            self.assertEqual(self.new(), 0)
        self.assertEqual(self.first()['match_count'], 2)

    def test_every_part_of_a_wish_has_to_fit(self):
        books = Category.objects.get(name='Books')
        self.make_item(title='Novel', category=books, price='300')
        self.make_item(title='Dear novel', category=books, price='301')
        self.make_item(title='Free novel', category=books, price=None, listing_type='donate')
        self.make_item(title='Novel holder', price='100')
        everything = self.add(category=books.id)
        self.assertEqual(everything.data['category_name'], 'Books')
        self.assertEqual(self.titles(everything.data['id']), ['Free novel', 'Dear novel', 'Novel'])
        wish = self.add(search='novel', category=books.id, max_price='300')
        self.assertEqual(self.titles(wish.data['id']), ['Free novel', 'Novel'])
        wish = self.add(search='novel', category=books.id, listing_type='sell', max_price='300')
        self.assertEqual(self.titles(wish.data['id']), ['Novel'])

    def test_only_available_items_of_other_people_match(self):
        wish = self.add(search='lamp')
        blocked = User.objects.create_user(username='blocked@example.com', is_active=False)
        self.make_item(owner=self.other)
        self.make_item(owner=blocked)
        self.make_item(is_hidden=True)
        self.make_item(status='reserved')
        self.make_item(status='completed')
        self.assertEqual(self.titles(wish.data['id']), [])
        self.assertEqual((self.first()['match_count'], self.new()), (0, 0))

    def test_an_item_for_two_wishes_counts_once(self):
        self.add(search='lamp')
        self.add(category=self.category.id)
        self.make_item()
        self.assertEqual([wish['new_count'] for wish in self.client.get(URL).data], [1, 1])
        self.assertEqual(self.new(), 1)

    def test_list_uses_the_same_number_of_queries_for_more_wishes(self):
        self.add(search='lamp')
        with self.assertNumQueries(2):
            self.client.get(URL)
        for word in ('chair', 'table', 'book'):
            self.add(search=word)
        with self.assertNumQueries(2):
            self.client.get(URL)

    def test_wrong_wishes_are_refused(self):
        for wish in (
            {}, {'search': '   '}, {'listing_type': 'sell', 'max_price': '10'},
            {'search': 'x' * 101}, {'search': 'lamp', 'max_price': '-1'},
            {'search': 'lamp', 'listing_type': 'rent'}, {'category': 99999},
        ):
            self.assertEqual(self.add(**wish).status_code, 400, wish)
        self.assertFalse(Wish.objects.exists())

    def test_same_wish_twice_and_too_many_wishes_are_refused(self):
        self.assertEqual(self.add(search='Lamp').status_code, 201)
        again = self.add(search='lamp')
        self.assertEqual(again.status_code, 400)
        self.assertEqual(again.data['detail'], 'This is already on your wishlist.')
        self.assertEqual(self.add(search='lamp', max_price='50').status_code, 201)
        for number in range(MAX_WISHES - 2):
            self.assertEqual(self.add(search=f'thing {number}').status_code, 201)
        self.assertEqual(self.add(search='one more').status_code, 400)

    def test_a_wishlist_is_private(self):
        pk = self.add(search='lamp').data['id']
        calls = (
            ('get', URL), ('post', URL), ('get', f'{URL}new/'), ('delete', f'{URL}{pk}/'),
            ('get', f'{URL}{pk}/matches/'), ('post', f'{URL}{pk}/seen/'),
        )
        self.client.force_authenticate(self.user)
        self.assertEqual(self.client.get(URL).data, [])
        for method, url in calls[3:]:
            self.assertEqual(getattr(self.client, method)(url).status_code, 404, url)
        self.client.force_authenticate(None)
        for method, url in calls:
            self.assertEqual(getattr(self.client, method)(url).status_code, 401, url)

    def test_delete_a_wish(self):
        pk = self.add(search='lamp').data['id']
        self.make_item()
        self.assertEqual(self.client.delete(f'{URL}{pk}/').status_code, 204)
        self.assertEqual((self.client.get(URL).data, self.new()), ([], 0))
