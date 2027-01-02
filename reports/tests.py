from django.contrib.auth.models import Permission
from django.urls import reverse

from items.models import Item, ItemRequest
from items.tests import ItemTestCase, User

from .models import Report


class ReportApiTests(ItemTestCase):
    def setUp(self):
        self.item = self.make_item()

    def report(self, sender=None, **data):
        self.client.force_authenticate(sender or self.other)
        return self.client.post('/api/reports/', {'reason': 'scam', **data}, format='json')

    def test_report_a_listing_and_a_person(self):
        response = self.report(item=self.item.id, details=' Fake photos ')
        self.assertEqual(response.status_code, 201, response.data)
        report = Report.objects.get()
        self.assertEqual((report.item, report.reported_user, report.reporter),
                         (self.item, self.user, self.other))
        self.assertEqual((report.item_title, report.details, report.status),
                         ('Lamp', 'Fake photos', 'open'))

        self.assertEqual(self.report(user=self.user.id).status_code, 201)
        self.assertIsNone(Report.objects.first().item)

    def test_wrong_reports_are_refused(self):
        for data in (
            {}, {'item': self.item.id, 'user': self.user.id}, {'item': 9999},
            {'item': self.item.id, 'reason': 'unknown'},
            {'item': self.item.id, 'details': 'x' * 501}, {'user': self.other.id},
        ):
            with self.subTest(data):
                self.assertEqual(self.report(**data).status_code, 400)
        self.assertEqual(self.report(self.user, item=self.item.id).status_code, 400)
        self.client.force_authenticate(None)
        self.assertEqual(self.client.post('/api/reports/', {}).status_code, 401)
        self.assertFalse(Report.objects.exists())

    def test_one_open_report_for_the_same_thing(self):
        self.report(item=self.item.id)
        self.assertEqual(self.report(item=self.item.id).status_code, 400)
        Report.objects.update(status='dismissed')
        self.assertEqual(self.report(item=self.item.id).status_code, 201)

    def test_a_report_stays_when_the_listing_is_deleted(self):
        self.report(item=self.item.id)
        self.item.delete()
        report = Report.objects.get()
        self.assertEqual((report.item, report.item_title), (None, 'Lamp'))


class AdminTests(ItemTestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(
            'admin@example.com', 'admin@example.com', 'strong-pass-123'
        )
        self.item = self.make_item()
        self.report = Report.objects.create(
            reporter=self.other, reported_user=self.user, item=self.item,
            item_title='Lamp', reason='scam', details='Fake photos',
        )
        self.client.force_login(self.admin)

    def run_action(self, model, action, *objects):
        return self.client.post(reverse(f'admin:{model}_changelist'), {
            'action': action, '_selected_action': [each.pk for each in objects],
        }, follow=True)

    def feed(self, user=None):
        self.client.force_authenticate(user)
        ids = [item['id'] for item in self.client.get(self.items_url).data['results']]
        self.client.force_authenticate(None)
        self.client.force_login(self.admin)
        return ids

    def test_every_admin_page_opens(self):
        deal = ItemRequest.objects.create(item=self.item, requester=self.other)
        self.assertContains(self.client.get(reverse('admin:index')), 'Open reports')
        for model, pk in (
            ('items_item', self.item.pk), ('items_itemrequest', deal.pk),
            ('reports_report', self.report.pk), ('auth_user', self.user.pk),
        ):
            with self.subTest(model):
                for url in (reverse(f'admin:{model}_changelist') + '?q=lamp',
                            reverse(f'admin:{model}_change', args=[pk])):
                    self.assertEqual(self.client.get(url).status_code, 200)

    def test_normal_users_cannot_open_the_admin(self):
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(reverse('admin:index')).status_code, 302)

    def test_dashboard_counts(self):
        self.make_item(is_hidden=True)
        ItemRequest.objects.create(item=self.item, requester=self.other, status='completed')
        response = self.client.get(reverse('admin:index'))
        for note in ('0 handled', '3 new this week, 0 blocked', '2 new this week, 1 hidden'):
            self.assertContains(response, note)

    def test_hidden_listing_is_gone_for_others_and_closes_waiting_requests(self):
        waiting = ItemRequest.objects.create(item=self.item, requester=self.other)
        self.assertEqual(self.feed(), [self.item.pk])
        self.run_action('reports_report', 'hide_listings', self.report)

        self.report.refresh_from_db()
        waiting.refresh_from_db()
        self.assertEqual((self.report.status, self.report.handled_by), ('resolved', self.admin))
        self.assertEqual(waiting.status, 'rejected')
        self.assertEqual(self.feed(), [])
        url = f'{self.items_url}{self.item.pk}/'
        for user, code in ((None, 404), (self.other, 404), (self.user, 200)):
            self.client.force_authenticate(user)
            self.assertEqual(self.client.get(url).status_code, code)
        # The owner cannot undo it, and nobody can request it.
        self.client.patch(url, {'is_hidden': False}, format='json')
        self.item.refresh_from_db()
        self.assertTrue(self.item.is_hidden)
        self.client.force_authenticate(self.other)
        self.assertEqual(
            self.client.post('/api/requests/', {'item': self.item.pk}).status_code, 400
        )
        self.client.force_authenticate(None)
        self.client.force_login(self.admin)
        self.run_action('items_item', 'show', self.item)
        self.assertEqual(self.feed(), [self.item.pk])

    def test_hiding_keeps_an_accepted_deal(self):
        Item.objects.filter(pk=self.item.pk).update(status='reserved')
        deal = ItemRequest.objects.create(
            item=self.item, requester=self.other, status='accepted'
        )
        self.run_action('items_item', 'hide', self.item)
        self.client.logout()
        self.assertEqual(self.scan(deal.pk).status_code, 200)

    def test_blocked_people_are_out_and_can_come_back(self):
        login = {'email': 'owner@example.com', 'password': 'strong-pass-123'}
        tokens = self.client.post('/api/auth/login/', login).data
        bearer = {'HTTP_AUTHORIZATION': f"Bearer {tokens['access']}"}
        self.assertEqual(self.client.get('/api/requests/sent/', **bearer).status_code, 200)

        self.run_action('reports_report', 'block_people', self.report)
        self.report.refresh_from_db()
        self.assertEqual(self.report.status, 'resolved')
        self.assertEqual(self.client.get('/api/requests/sent/', **bearer).status_code, 401)
        self.assertEqual(self.client.post('/api/auth/login/', login).status_code, 401)
        self.assertEqual(self.client.post(
            '/api/auth/refresh/', {'refresh': tokens['refresh']}
        ).status_code, 401)
        self.assertEqual(self.feed(self.other), [])

        self.run_action('auth_user', 'unblock', self.user)
        self.assertEqual(self.client.post('/api/auth/login/', login).status_code, 200)
        self.assertEqual(self.feed(self.other), [self.item.pk])

    def test_requests_of_blocked_people_cannot_be_accepted(self):
        waiting = ItemRequest.objects.create(item=self.item, requester=self.other)
        self.run_action('auth_user', 'block', self.other)
        self.client.force_authenticate(self.user)
        response = self.client.post(f'/api/requests/{waiting.pk}/accept/')
        self.assertEqual(response.status_code, 400)

    def test_admins_cannot_block_themselves_or_a_superuser(self):
        helper = User.objects.create_user('helper@example.com', password='x', is_staff=True)
        helper.user_permissions.set(Permission.objects.filter(
            codename__in=['view_user', 'change_user']
        ))
        self.client.force_login(helper)
        self.run_action('auth_user', 'block', helper, self.admin, self.other)
        active = {user.pk: user.is_active for user in User.objects.all()}
        self.assertEqual(
            (active[helper.pk], active[self.admin.pk], active[self.other.pk]),
            (True, True, False),
        )
        # A helper cannot make itself a superuser either.
        self.client.post(reverse('admin:auth_user_change', args=[helper.pk]), {
            'first_name': 'Helper', 'is_superuser': 'on',
            'profile-TOTAL_FORMS': 0, 'profile-INITIAL_FORMS': 0,
        })
        helper.refresh_from_db()
        self.assertFalse(helper.is_superuser)

    def test_dismiss_changes_nothing_else(self):
        self.run_action('reports_report', 'dismiss', self.report)
        self.report.refresh_from_db()
        self.item.refresh_from_db()
        self.assertEqual(self.report.status, 'dismissed')
        self.assertFalse(self.item.is_hidden)

    def test_admin_edits_the_text_but_not_the_status(self):
        self.client.post(reverse('admin:items_item_change', args=[self.item.pk]), {
            'title': 'Desk lamp', 'description': '', 'category': self.category.pk,
            'condition': 'good', 'location': '', 'status': 'completed',
            'images-TOTAL_FORMS': 0, 'images-INITIAL_FORMS': 0,
        })
        self.item.refresh_from_db()
        self.assertEqual((self.item.title, self.item.status), ('Desk lamp', 'available'))
