from datetime import timedelta

from .models import ItemRequest, today_in_nepal
from .tests import ItemTestCase


class BorrowTests(ItemTestCase):
    url = '/api/requests/'

    def setUp(self):
        self.item = self.make_item(listing_type='borrow', price=None)

    def day(self, offset):
        return (today_in_nepal() + timedelta(days=offset)).isoformat()

    def ask(self, start=0, back=3, **changes):
        self.client.force_authenticate(self.other)
        return self.client.post(self.url, {
            'item': self.item.id, 'start_date': self.day(start),
            'return_date': self.day(back), **changes,
        }, format='json')

    def act(self, pk, action, user=None):
        self.client.force_authenticate(user or self.user)
        return self.client.post(f'{self.url}{pk}/{action}/')

    def edit_item(self, **changes):
        self.client.force_authenticate(self.user)
        return self.client.patch(
            f'{self.items_url}{self.item.id}/', changes, format='json'
        )

    def lend(self):
        pk = self.ask().data['id']
        self.assertEqual(self.act(pk, 'accept').status_code, 200)
        self.assertEqual(self.act(pk, 'handover').status_code, 200)
        return pk

    def assertItemStatus(self, status):
        self.item.refresh_from_db()
        self.assertEqual(self.item.status, status)

    def test_borrow_and_return(self):
        response = self.ask(start=1, back=5)
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data['start_date'], self.day(1))
        self.assertEqual(response.data['return_date'], self.day(5))
        pk = response.data['id']

        self.act(pk, 'accept')
        response = self.act(pk, 'handover')
        self.assertEqual(response.data['status'], 'accepted')
        self.assertIsNotNone(response.data['handed_over_at'])
        self.assertFalse(response.data['is_late'])
        self.assertItemStatus('reserved')

        response = self.act(pk, 'returned')
        self.assertEqual(response.data['status'], 'completed')
        self.assertIsNotNone(response.data['returned_at'])
        self.assertItemStatus('available')
        self.assertEqual(self.act(pk, 'returned').status_code, 400)
        # The item can be borrowed again.
        self.assertEqual(self.ask().status_code, 201)

    def test_dates_are_checked(self):
        for changes in (
            {'start_date': None}, {'return_date': None}, {'start_date': self.day(-1)},
            {'start_date': self.day(4)}, {'return_date': self.day(366)},
            {'return_date': 'soon'},
        ):
            with self.subTest(changes):
                self.assertEqual(self.ask(**changes).status_code, 400)
        self.assertEqual(ItemRequest.objects.count(), 0)
        self.assertEqual(self.ask(start=0, back=0).status_code, 201)

    def test_other_types_have_no_dates_or_handover(self):
        self.item = self.make_item()
        self.assertEqual(self.ask().status_code, 400)
        response = self.ask(start_date=None, return_date=None)
        self.assertEqual(response.status_code, 201)
        self.act(response.data['id'], 'accept')
        self.assertEqual(self.act(response.data['id'], 'handover').status_code, 400)

    def test_steps_must_be_in_order_and_by_the_owner(self):
        pk = self.ask().data['id']
        self.assertEqual(self.act(pk, 'handover').status_code, 400)
        self.act(pk, 'accept')
        self.assertEqual(self.act(pk, 'returned').status_code, 400)
        self.assertEqual(self.act(pk, 'handover', self.other).status_code, 403)
        self.act(pk, 'handover')
        self.assertEqual(self.act(pk, 'handover').status_code, 400)
        self.assertEqual(self.act(pk, 'returned', self.other).status_code, 403)

    def test_late_only_while_lent_out(self):
        pk = self.lend()
        request = ItemRequest.objects.filter(pk=pk)
        late = lambda: self.client.get(f'{self.url}received/').data[0]['is_late']
        request.update(return_date=today_in_nepal())
        self.assertFalse(late())
        request.update(return_date=today_in_nepal() - timedelta(days=1))
        self.assertTrue(late())
        self.act(pk, 'returned')
        self.assertFalse(late())

    def test_old_request_cannot_be_accepted(self):
        pk = self.ask().data['id']
        ItemRequest.objects.filter(pk=pk).update(
            return_date=today_in_nepal() - timedelta(days=1)
        )
        self.assertEqual(self.act(pk, 'accept').status_code, 400)

    def test_lent_out_item_is_protected(self):
        pk = self.lend()
        self.assertEqual(self.act(pk, 'reject').status_code, 400)
        self.assertEqual(self.act(pk, 'cancel', self.other).status_code, 400)
        for status in ('available', 'completed'):
            response = self.edit_item(status=status)
            self.assertEqual(response.status_code, 400)
            self.assertIn('lent out', response.data['detail'])
        response = self.client.delete(f'{self.items_url}{self.item.id}/')
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.edit_item(title='New title').status_code, 200)
        self.assertItemStatus('reserved')

    def test_accepted_item_cannot_be_completed_before_handover(self):
        pk = self.ask().data['id']
        self.act(pk, 'accept')
        self.assertEqual(self.edit_item(status='completed').status_code, 400)
        self.assertEqual(self.act(pk, 'cancel', self.other).status_code, 200)
        self.assertItemStatus('available')

    def test_type_is_fixed_while_requests_are_open(self):
        pk = self.ask().data['id']
        changes = {'listing_type': 'sell', 'price': '50.00'}
        self.assertEqual(self.edit_item(**changes).status_code, 400)
        self.act(pk, 'reject')
        self.assertEqual(self.edit_item(**changes).status_code, 200)
