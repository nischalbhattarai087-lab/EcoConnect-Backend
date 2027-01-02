from items.models import ItemRequest
from items.tests import ItemTestCase, User

from .models import Message


class ChatTests(ItemTestCase):
    """self.user owns the item and self.other asks for it."""

    url = '/api/chats/'

    def setUp(self):
        self.item = self.make_item()
        self.chat = self.make_chat(self.item, self.other)

    def make_chat(self, item, requester, **changes):
        return ItemRequest.objects.create(
            item=item, requester=requester, listing_type=item.listing_type, **changes
        )

    def send(self, user, text='Hello', chat=None):
        self.client.force_authenticate(user)
        return self.client.post(
            f'{self.url}{(chat or self.chat).id}/messages/', {'text': text}, format='json'
        )

    def get(self, user, path='', **params):
        self.client.force_authenticate(user)
        response = self.client.get(f'{self.url}{path}', params)
        self.assertEqual(response.status_code, 200, response.data)
        return response.data

    def read(self, user, up_to):
        self.client.force_authenticate(user)
        return self.client.post(
            f'{self.url}{self.chat.id}/read/', {'up_to': up_to}, format='json'
        )

    def unread(self, user):
        return self.get(user, 'unread/')['unread_count']

    def test_both_people_can_talk(self):
        first = self.send(self.other, '  Is it still there?  ')
        self.assertEqual(first.status_code, 201)
        self.assertEqual(first.data['text'], 'Is it still there?')
        self.assertTrue(first.data['is_mine'])
        self.assertEqual(self.send(self.user, 'Yes').status_code, 201)

        page = self.get(self.user, f'{self.chat.id}/messages/')
        self.assertEqual(
            [(m['text'], m['is_mine']) for m in page['messages']],
            [('Is it still there?', False), ('Yes', True)],
        )
        self.assertFalse(page['has_more'])
        self.assertTrue(page['can_write'])

    def test_nobody_else_can_see_or_join_a_chat(self):
        self.send(self.other)
        stranger = User.objects.create_user('c@example.com', 'c@example.com', 'x-pass-123')
        path = f'{self.url}{self.chat.id}/'
        self.assertEqual(self.send(stranger).status_code, 404)
        self.assertEqual(self.client.get(f'{path}messages/').status_code, 404)
        self.assertEqual(
            self.client.post(f'{path}read/', {'up_to': 1}, format='json').status_code, 404
        )
        self.assertEqual(self.get(stranger), [])
        self.assertEqual(self.unread(stranger), 0)

        self.client.force_authenticate(None)
        for address in (self.url, f'{self.url}unread/', f'{path}messages/'):
            self.assertEqual(self.client.get(address).status_code, 401)

    def test_empty_and_too_long_messages_are_refused(self):
        for text in ('', '   ', 'x' * 1001):
            self.assertEqual(self.send(self.user, text).status_code, 400)
        self.assertEqual(self.send(self.user, 'x' * 1000).status_code, 201)

    def test_closed_requests_can_be_read_but_not_written(self):
        self.send(self.other)
        for status, allowed in [('accepted', True), ('completed', True),
                                ('rejected', False), ('cancelled', False)]:
            ItemRequest.objects.filter(pk=self.chat.pk).update(status=status)
            code = self.send(self.user).status_code
            self.assertEqual(code, 201 if allowed else 400, status)
            page = self.get(self.other, f'{self.chat.id}/messages/')
            self.assertEqual(page['can_write'], allowed, status)
            self.assertTrue(page['messages'])

    def test_long_chats_load_in_parts(self):
        ids = [
            Message.objects.create(
                item_request=self.chat, sender=self.user, text=str(n)
            ).id for n in range(60)
        ]
        path = f'{self.chat.id}/messages/'

        def load(**params):
            page = self.get(self.other, path, **params)
            return [m['id'] for m in page['messages']], page['has_more']

        self.assertEqual(load(), (ids[10:], True))
        self.assertEqual(load(before=ids[10]), (ids[:10], False))
        self.assertEqual(load(after=ids[57]), (ids[58:], False))
        self.assertEqual(load(after=0), (ids[:50], True))
        self.assertEqual(load(after=ids[-1]), ([], False))
        for params in ({'after': 'x'}, {'after': 1, 'before': 2}):
            response = self.client.get(f'{self.url}{path}', params)
            self.assertEqual(response.status_code, 400)

    def test_unread_messages(self):
        first = self.send(self.other, 'One').data['id']
        self.send(self.other, 'Two')
        self.assertEqual((self.unread(self.user), self.unread(self.other)), (2, 0))

        # Loading alone changes nothing, and nobody can read for someone else.
        self.get(self.user, f'{self.chat.id}/messages/')
        self.read(self.other, 10**9)
        self.assertEqual(self.unread(self.user), 2)

        self.assertEqual(self.read(self.user, first).status_code, 204)
        self.assertEqual(self.unread(self.user), 1)
        self.assertEqual(self.get(self.user)[0]['unread_count'], 1)
        self.read(self.user, 10**9)
        self.assertEqual(self.unread(self.user), 0)

    def test_chat_list_shows_the_latest_chat_first(self):
        self.make_chat(self.make_item(), self.other)  # Nobody wrote here.
        newer = self.make_chat(self.make_item(title='Bike'), self.other)
        self.send(self.other, 'About the bike', newer)
        self.send(self.other, 'One')
        self.send(self.user, 'Two')

        chats = self.get(self.other)
        self.assertEqual([chat['request']['id'] for chat in chats], [self.chat.id, newer.id])
        self.assertEqual(chats[0]['last_message']['text'], 'Two')
        self.assertFalse(chats[0]['last_message']['is_mine'])
        self.assertEqual([chat['unread_count'] for chat in chats], [1, 0])
        self.assertFalse(chats[0]['request']['is_owner'])

        with self.assertNumQueries(3):
            self.get(self.user)
