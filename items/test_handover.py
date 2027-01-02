from datetime import timedelta

from django.utils import timezone

from .models import HandoverQR, ItemRequest
from .tests import ItemTestCase, User


class HandoverQRTests(ItemTestCase):
    def setUp(self):
        self.item = self.make_item(status='reserved')
        self.deal = ItemRequest.objects.create(
            item=self.item, requester=self.other, status='accepted'
        )
        self.pk = self.deal.pk

    def assertOpen(self):
        self.deal.refresh_from_db()
        self.item.refresh_from_db()
        self.assertEqual((self.deal.status, self.item.status), ('accepted', 'reserved'))

    def test_scanning_finishes_a_sale(self):
        response = self.get_code(self.pk)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data['code']), 8)
        self.assertEqual(response.data['expires_in'], 300)
        code = response.data['code']

        response = self.scan(self.pk, code=f' {code.lower()} ')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['status'], 'completed')
        self.assertEqual(response.data['item']['status'], 'completed')
        self.assertIsNotNone(response.data['completed_at'])
        self.assertIsNotNone(HandoverQR.objects.get().used_at)
        self.assertEqual(self.scan(self.pk, code=code).status_code, 400)

    def test_the_code_itself_is_not_stored_or_sent_to_the_owner(self):
        code = self.get_code(self.pk).data['code']
        self.assertNotIn(code, HandoverQR.objects.get().code_hash)
        self.client.force_authenticate(self.user)
        response = self.client.get('/api/requests/received/')
        self.assertNotIn(code, response.content.decode())

    def test_only_the_requester_gets_a_code_and_only_the_owner_scans(self):
        third = User.objects.create_user(username='third@example.com', password='x')
        self.assertEqual(self.get_code(self.pk, self.user).status_code, 403)
        self.assertEqual(self.get_code(self.pk, third).status_code, 404)
        code = self.get_code(self.pk).data['code']
        self.assertEqual(self.scan(self.pk, self.other, code).status_code, 403)
        self.assertEqual(self.scan(self.pk, third, code).status_code, 404)
        self.client.force_authenticate(None)
        for action in ('qr', 'handover'):
            self.assertEqual(
                self.client.post(f'/api/requests/{self.pk}/{action}/').status_code, 401
            )
        self.assertOpen()

    def test_wrong_old_and_expired_codes_are_refused(self):
        old = self.get_code(self.pk).data['code']
        code = self.get_code(self.pk).data['code']
        for wrong in ('', 'WRONG', old, 'x' * 30):
            with self.subTest(wrong):
                self.assertEqual(self.scan(self.pk, code=wrong).status_code, 400)
        HandoverQR.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        response = self.scan(self.pk, code=code)
        self.assertEqual(response.status_code, 400)
        self.assertIn('expired', response.data['detail'])
        self.assertOpen()

    def test_a_code_belongs_to_one_request(self):
        second = ItemRequest.objects.create(
            item=self.make_item(status='reserved'), requester=self.other, status='accepted'
        )
        self.get_code(self.pk)
        code = self.get_code(second.pk).data['code']
        self.assertEqual(self.scan(self.pk, code=code).status_code, 400)
        self.assertOpen()

    def test_only_accepted_requests_have_a_code(self):
        for status in ('pending', 'rejected', 'cancelled', 'completed'):
            with self.subTest(status):
                ItemRequest.objects.filter(pk=self.pk).update(status=status)
                self.assertEqual(self.get_code(self.pk).status_code, 400)

    def test_a_code_stops_working_when_the_deal_is_cancelled(self):
        code = self.get_code(self.pk).data['code']
        self.client.post(f'/api/requests/{self.pk}/cancel/')
        self.assertEqual(self.scan(self.pk, code=code).status_code, 400)

    def test_a_lent_out_item_has_no_new_code(self):
        item = self.make_item(listing_type='borrow', price=None, status='reserved')
        pk = ItemRequest.objects.create(
            item=item, requester=self.other, status='accepted', listing_type='borrow'
        ).pk
        self.assertEqual(self.scan(pk).status_code, 200)
        self.assertEqual(self.get_code(pk).status_code, 400)
