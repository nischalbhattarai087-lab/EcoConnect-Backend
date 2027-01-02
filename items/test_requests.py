from .models import Item, ItemRequest
from .tests import ItemTestCase, User


class ItemRequestTests(ItemTestCase):
    url = '/api/requests/'

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.third = User.objects.create_user(
            username='third@example.com', email='third@example.com',
            password='strong-pass-123', first_name='Bina',
        )

    def setUp(self):
        self.item = self.make_item()

    def post(self, user, path='', data=None):
        self.client.force_authenticate(user)
        return self.client.post(self.url + path, data or {}, format='json')

    def ask(self, user, **changes):
        response = self.post(user, data={'item': self.item.id, **changes})
        self.assertEqual(response.status_code, 201, response.data)
        return response.data['id']

    def box(self, user, name, **params):
        self.client.force_authenticate(user)
        response = self.client.get(f'{self.url}{name}/', params)
        self.assertEqual(response.status_code, 200, response.data)
        return [request['id'] for request in response.data]

    def set_item_status(self, status):
        self.client.force_authenticate(self.user)
        return self.client.patch(
            f'{self.items_url}{self.item.id}/', {'status': status}, format='json'
        )

    def assertState(self, item, **requests):
        self.item.refresh_from_db()
        self.assertEqual(self.item.status, item)
        for pk, status in requests.items():
            self.assertEqual(ItemRequest.objects.get(pk=pk[1:]).status, status)

    def test_login_is_needed(self):
        self.assertEqual(self.post(None, data={'item': self.item.id}).status_code, 401)
        self.assertEqual(self.client.get(f'{self.url}sent/').status_code, 401)
        self.assertEqual(self.client.get(f'{self.url}received/').status_code, 401)

    def test_send_and_list_requests(self):
        response = self.post(
            self.third, data={'item': self.item.id, 'message': ' Is it free on Sunday? '}
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data['status'], 'pending')
        self.assertEqual(response.data['message'], 'Is it free on Sunday?')
        self.assertEqual(response.data['requester_name'], 'Bina')
        self.assertEqual(response.data['item']['title'], 'Lamp')
        self.assertNotIn('@', str(response.data))

        pk = response.data['id']
        self.assertEqual(self.box(self.third, 'sent'), [pk])
        self.assertEqual(self.box(self.third, 'received'), [])
        self.assertEqual(self.box(self.user, 'received', item=self.item.id), [pk])
        self.assertEqual(self.box(self.user, 'received', item=self.item.id + 1), [])
        self.assertEqual(self.box(self.other, 'sent') + self.box(self.other, 'received'), [])
        self.assertEqual(
            self.client.get(f'{self.url}sent/', {'item': 'abc'}).status_code, 400
        )

    def test_requests_that_are_not_allowed(self):
        self.assertEqual(self.post(self.user, data={'item': self.item.id}).status_code, 400)
        self.assertEqual(self.post(self.other, data={'item': 99999}).status_code, 400)
        self.assertEqual(
            self.post(self.other, data={'item': self.item.id, 'message': 'a' * 501}).status_code,
            400,
        )
        self.ask(self.other)
        self.assertEqual(self.post(self.other, data={'item': self.item.id}).status_code, 400)
        for status in ('reserved', 'completed'):
            Item.objects.filter(pk=self.item.pk).update(status=status)
            self.assertEqual(self.post(self.third, data={'item': self.item.id}).status_code, 400)
        self.assertEqual(ItemRequest.objects.count(), 1)

    def test_accept_reserves_item_and_rejects_others(self):
        chosen, loser = self.ask(self.other), self.ask(self.third)
        response = self.post(self.user, f'{chosen}/accept/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['status'], 'accepted')
        self.assertEqual(response.data['item']['status'], 'reserved')
        self.assertState('reserved', **{f'r{chosen}': 'accepted', f'r{loser}': 'rejected'})
        self.assertEqual(self.post(self.user, f'{loser}/accept/').status_code, 400)
        self.assertEqual(self.post(self.user, f'{chosen}/accept/').status_code, 400)

    def test_only_one_request_can_be_accepted(self):
        first, second = self.ask(self.other), self.ask(self.third)
        ItemRequest.objects.filter(pk=first).update(status='accepted')
        self.assertEqual(self.post(self.user, f'{second}/accept/').status_code, 400)

    def test_only_the_right_person_can_answer(self):
        pk = self.ask(self.other)
        for action in ('accept', 'reject'):
            self.assertEqual(self.post(self.other, f'{pk}/{action}/').status_code, 403)
        self.assertEqual(self.post(self.user, f'{pk}/cancel/').status_code, 403)
        for action in ('accept', 'reject', 'cancel'):
            self.assertEqual(self.post(self.third, f'{pk}/{action}/').status_code, 404)
        self.assertState('available', **{f'r{pk}': 'pending'})

    def test_reject_then_ask_again(self):
        pk = self.ask(self.other)
        self.assertEqual(self.post(self.user, f'{pk}/reject/').status_code, 200)
        self.assertState('available', **{f'r{pk}': 'rejected'})
        self.assertEqual(self.post(self.user, f'{pk}/reject/').status_code, 400)
        self.assertEqual(self.post(self.other, f'{pk}/cancel/').status_code, 400)
        self.ask(self.other)

    def test_closing_an_accepted_request_frees_the_item(self):
        for user, action, result in (
            (self.other, 'cancel', 'cancelled'), (self.user, 'reject', 'rejected'),
        ):
            with self.subTest(action):
                pk = self.ask(self.other)
                self.post(self.user, f'{pk}/accept/')
                self.assertEqual(self.post(user, f'{pk}/{action}/').status_code, 200)
                self.assertState('available', **{f'r{pk}': result})

    def test_only_the_handover_finishes_an_accepted_sale(self):
        chosen = self.ask(self.other)
        self.post(self.user, f'{chosen}/accept/')
        for status in ('available', 'completed'):
            self.assertEqual(self.set_item_status(status).status_code, 400)
        self.assertState('reserved', **{f'r{chosen}': 'accepted'})
        self.assertEqual(self.scan(chosen).status_code, 200)
        self.assertState('completed', **{f'r{chosen}': 'completed'})
        self.assertEqual(self.post(self.other, f'{chosen}/cancel/').status_code, 400)

    def test_completing_the_item_rejects_waiting_requests(self):
        pk = self.ask(self.other)
        self.assertEqual(self.set_item_status('completed').status_code, 200)
        self.assertState('completed', **{f'r{pk}': 'rejected'})

    def test_item_with_accepted_request_cannot_be_deleted(self):
        pk = self.ask(self.other)
        self.post(self.user, f'{pk}/accept/')
        item_url = f'{self.items_url}{self.item.id}/'
        self.assertEqual(self.client.delete(item_url).status_code, 400)
        self.post(self.user, f'{pk}/reject/')
        self.assertEqual(self.client.delete(item_url).status_code, 204)
        self.assertEqual(ItemRequest.objects.count(), 0)
        self.assertEqual(self.client.delete(item_url).status_code, 404)
