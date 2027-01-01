from .models import Item, ItemRequest
from .tests import ItemTestCase


class ExchangeTests(ItemTestCase):
    url = '/api/requests/'

    def setUp(self):
        self.item = self.make_item(listing_type='exchange', price=None)
        self.offer = self.make_item(owner=self.other, title='Offered bag')

    def ask(self, user=None, **changes):
        self.client.force_authenticate(user or self.other)
        data = {'item': self.item.id, 'offered_item': self.offer.id, **changes}
        return self.client.post(self.url, data, format='json')

    def act(self, pk, action, user=None):
        self.client.force_authenticate(user or self.user)
        return self.client.post(f'{self.url}{pk}/{action}/')

    def edit(self, item, **changes):
        self.client.force_authenticate(item.owner)
        return self.client.patch(f'{self.items_url}{item.id}/', changes, format='json')

    def delete(self, item):
        self.client.force_authenticate(item.owner)
        return self.client.delete(f'{self.items_url}{item.id}/')

    def assertItems(self, status):
        statuses = Item.objects.filter(
            pk__in=[self.item.pk, self.offer.pk]
        ).values_list('status', flat=True)
        self.assertEqual(list(statuses), [status, status])

    def assertRequest(self, pk, status):
        self.assertEqual(ItemRequest.objects.get(pk=pk).status, status)

    def test_exchange_from_offer_to_swap(self):
        response = self.ask()
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data['offered_item']['title'], 'Offered bag')
        self.assertItems('available')
        pk = response.data['id']
        self.assertEqual(self.act(pk, 'exchanged').status_code, 400)

        self.assertEqual(self.act(pk, 'accept').status_code, 200)
        self.assertItems('reserved')
        self.assertEqual(self.act(pk, 'exchanged', self.other).status_code, 403)

        response = self.act(pk, 'exchanged')
        self.assertEqual(response.data['status'], 'completed')
        self.assertEqual(response.data['offered_item']['status'], 'completed')
        self.assertItems('completed')
        self.assertEqual(self.act(pk, 'exchanged').status_code, 400)

    def test_offer_is_checked(self):
        not_mine = self.make_item()
        reserved = self.make_item(owner=self.other, status='reserved')
        for offered in (None, not_mine.id, reserved.id, self.item.id, 99999):
            with self.subTest(offered):
                self.assertEqual(self.ask(offered_item=offered).status_code, 400)
        sale = self.make_item()
        self.assertEqual(self.ask(item=sale.id).status_code, 400)
        self.assertEqual(ItemRequest.objects.count(), 0)

    def test_both_items_are_free_again_after_reject_or_cancel(self):
        for action, user in (('reject', self.user), ('cancel', self.other)):
            with self.subTest(action):
                pk = self.ask().data['id']
                self.act(pk, 'accept')
                self.assertEqual(self.act(pk, action, user).status_code, 200)
                self.assertItems('available')

    def test_accepting_closes_everything_else_about_both_items(self):
        second = self.make_item(listing_type='exchange', price=None)
        chosen = self.ask().data['id']
        elsewhere = self.ask(item=second.id).data['id']
        wanted = self.ask(self.user, item=self.offer.id, offered_item=None).data['id']
        self.act(chosen, 'accept')
        self.assertRequest(elsewhere, 'cancelled')
        self.assertRequest(wanted, 'rejected')
        self.assertEqual(self.act(elsewhere, 'accept').status_code, 400)
        self.assertEqual(self.ask(item=second.id).status_code, 400)

    def test_accepting_a_sale_withdraws_the_item_as_an_offer(self):
        offered = self.ask().data['id']
        sale = self.ask(self.user, item=self.offer.id, offered_item=None).data['id']
        self.assertEqual(self.act(sale, 'accept', self.other).status_code, 200)
        self.assertRequest(offered, 'cancelled')

    def test_offer_that_is_not_available_cannot_be_accepted(self):
        pk = self.ask().data['id']
        self.edit(self.offer, status='reserved')
        self.assertEqual(self.act(pk, 'accept').status_code, 400)
        self.edit(self.offer, status='available')
        self.assertEqual(self.act(pk, 'accept').status_code, 200)

    def test_finished_or_deleted_offer_is_withdrawn(self):
        pk = self.ask().data['id']
        self.edit(self.offer, status='completed')
        self.assertRequest(pk, 'cancelled')
        self.edit(self.offer, status='available')
        pk = self.ask().data['id']
        self.assertEqual(self.delete(self.offer).status_code, 204)
        self.assertRequest(pk, 'cancelled')
        self.assertEqual(self.act(pk, 'accept').status_code, 400)
        self.assertIsNone(self.client.get(f'{self.url}received/').data[0]['offered_item'])

    def test_both_items_are_protected_during_an_exchange(self):
        pk = self.ask().data['id']
        self.act(pk, 'accept')
        for item in (self.item, self.offer):
            for status in ('available', 'completed'):
                self.assertEqual(self.edit(item, status=status).status_code, 400)
            self.assertEqual(self.delete(item).status_code, 400)
        self.assertItems('reserved')

    def test_old_requests_without_an_offer(self):
        old = ItemRequest.objects.create(item=self.item, requester=self.other)
        self.assertEqual(self.act(old.pk, 'accept').status_code, 400)
        # One that was accepted before offers existed can still be finished.
        ItemRequest.objects.filter(pk=old.pk).update(status='accepted')
        Item.objects.filter(pk=self.item.pk).update(status='reserved')
        self.assertEqual(self.act(old.pk, 'exchanged').status_code, 200)
        self.item.refresh_from_db()
        self.assertEqual(self.item.status, 'completed')

    def test_only_exchange_items_can_be_exchanged(self):
        sale = self.make_item()
        pk = self.ask(item=sale.id, offered_item=None).data['id']
        self.act(pk, 'accept')
        self.assertEqual(self.act(pk, 'exchanged').status_code, 400)
