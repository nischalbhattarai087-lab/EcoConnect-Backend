from datetime import timedelta
from importlib import import_module

from django.apps import apps
from django.utils import timezone

from .models import Item, ItemRequest
from .tests import ItemTestCase, User


class DonateAndHistoryTests(ItemTestCase):
    url = '/api/requests/'

    def setUp(self):
        self.item = self.make_item(listing_type='donate', price=None)

    def ask(self, item=None, user=None, **changes):
        self.client.force_authenticate(user or self.other)
        response = self.client.post(
            self.url, {'item': (item or self.item).id, **changes}, format='json'
        )
        self.assertEqual(response.status_code, 201, response.data)
        return response.data['id']

    def act(self, pk, action, user=None):
        self.client.force_authenticate(user or self.user)
        return self.client.post(f'{self.url}{pk}/{action}/')

    def edit(self, item, **changes):
        self.client.force_authenticate(item.owner)
        return self.client.patch(f'{self.items_url}{item.id}/', changes, format='json')

    def delete(self, item):
        self.client.force_authenticate(item.owner)
        return self.client.delete(f'{self.items_url}{item.id}/')

    def history(self, user):
        self.client.force_authenticate(user)
        response = self.client.get(f'{self.url}history/')
        self.assertEqual(response.status_code, 200)
        return response.data

    def donate(self):
        pk = self.ask()
        self.act(pk, 'accept')
        self.assertEqual(self.act(pk, 'donated').status_code, 200)
        return pk

    def test_donate_from_request_to_given_away(self):
        pk = self.ask()
        self.assertEqual(self.act(pk, 'donated').status_code, 400)
        self.act(pk, 'accept')
        self.assertEqual(self.act(pk, 'donated', self.other).status_code, 403)

        response = self.act(pk, 'donated')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['status'], 'completed')
        self.assertEqual(response.data['item']['status'], 'completed')
        self.assertIsNotNone(response.data['completed_at'])
        for action in ('donated', 'reject'):
            self.assertEqual(self.act(pk, action).status_code, 400)
        self.assertEqual(self.act(pk, 'cancel', self.other).status_code, 400)

    def test_only_donations_can_be_donated(self):
        pk = self.ask(self.make_item())
        self.act(pk, 'accept')
        self.assertEqual(self.act(pk, 'donated').status_code, 400)

    def test_history_shows_finished_deals_to_both_people_only(self):
        self.assertEqual(self.client.get(f'{self.url}history/').status_code, 401)
        third = User.objects.create_user(
            username='third@example.com', email='third@example.com',
            password='strong-pass-123',
        )
        pk = self.ask()
        self.act(pk, 'accept')
        rejected = self.ask(self.make_item())
        self.act(rejected, 'reject')
        self.assertEqual(self.history(self.user), [])

        self.act(pk, 'donated')
        for user, is_owner in ((self.user, True), (self.other, False)):
            [deal] = self.history(user)
            self.assertEqual((deal['id'], deal['is_owner']), (pk, is_owner))
            self.assertEqual(deal['listing_type'], 'donate')
        self.assertEqual(self.history(third), [])

    def test_every_type_reaches_the_history_latest_first(self):
        today = timezone.localdate()
        borrow = self.make_item(listing_type='borrow', price=None)
        swap = self.make_item(listing_type='exchange', price=None)
        sale = self.make_item()
        bag = self.make_item(owner=self.other)
        later = today + timedelta(days=3)
        # Asked for in another order than they are finished in.
        asked = [
            (self.ask(sale), sale, None),
            (self.ask(), None, ['donated']),
            (self.ask(swap, offered_item=bag.id), None, ['exchanged']),
            (self.ask(borrow, start_date=later, return_date=later), None,
             ['handover', 'returned']),
        ]
        for pk, item, actions in reversed(asked):
            self.assertEqual(self.act(pk, 'accept').status_code, 200)
            if item:
                self.assertEqual(self.edit(item, status='completed').status_code, 200)
            for action in actions or []:
                self.assertEqual(self.act(pk, action).status_code, 200)
        deals = self.history(self.user)
        self.assertEqual([deal['id'] for deal in deals], [pk for pk, _, _ in asked])
        self.assertEqual([deal['listing_type'] for deal in deals],
                         ['sell', 'donate', 'exchange', 'borrow'])
        self.assertTrue(all(deal['completed_at'] for deal in deals))

    def test_history_keeps_the_type_of_the_deal(self):
        self.donate()
        response = self.edit(self.item, listing_type='sell', price='50', status='available')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.history(self.other)[0]['listing_type'], 'donate')

    def test_items_in_the_history_cannot_be_deleted(self):
        self.donate()
        swap = self.make_item(listing_type='exchange', price=None)
        bag = self.make_item(owner=self.other)
        pk = self.ask(swap, offered_item=bag.id)
        self.act(pk, 'accept')
        self.act(pk, 'exchanged')
        for item in (self.item, swap, bag):
            self.assertEqual(self.delete(item).status_code, 400)
        self.assertEqual(Item.objects.count(), 3)
        self.assertEqual(self.delete(self.make_item()).status_code, 204)

    def test_old_requests_are_filled_in(self):
        returned = timezone.now()
        old = ItemRequest.objects.create(
            item=self.item, requester=self.other, status='completed', returned_at=returned
        )
        unknown = ItemRequest.objects.create(
            item=self.make_item(), requester=self.other, status='completed'
        )
        import_module('items.migrations.0007_request_history').fill_old_requests(apps, None)
        old.refresh_from_db()
        unknown.refresh_from_db()
        self.assertEqual((old.listing_type, old.completed_at), ('donate', returned))
        self.assertEqual((unknown.listing_type, unknown.completed_at), ('sell', None))
        self.assertEqual(len(self.history(self.user)), 2)
