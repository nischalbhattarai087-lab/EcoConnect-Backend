from django.db import IntegrityError, transaction

from items.models import ItemRequest
from items.tests import ItemTestCase, User

from .models import Review


class ReviewTests(ItemTestCase):
    """self.user owns the item and self.other got it."""

    url = '/api/reviews/'

    def setUp(self):
        self.deal = self.make_deal()

    def make_deal(self, status='completed'):
        item = self.make_item()
        return ItemRequest.objects.create(
            item=item, requester=self.other, listing_type=item.listing_type, status=status,
        )

    def review(self, user, deal=None, **changes):
        self.client.force_authenticate(user)
        data = {'request': (deal or self.deal).id, 'rating': 5, 'comment': 'Great', **changes}
        return self.client.post(self.url, data, format='json')

    def about(self, user):
        return self.client.get(self.url, {'user': user.id})

    def test_both_people_review_each_other(self):
        response = self.review(self.other, rating=4, comment='  Friendly  ')
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data['request'], self.deal.id)
        self.assertEqual(response.data['comment'], 'Friendly')
        self.assertEqual(self.review(self.user, comment='').status_code, 201)

        self.assertEqual(
            set(Review.objects.values_list('reviewer', 'reviewed_user', 'rating')),
            {(self.other.id, self.user.id, 4), (self.user.id, self.other.id, 5)},
        )

    def test_one_review_per_deal(self):
        self.review(self.other)
        again = self.review(self.other, rating=1)
        self.assertEqual(again.status_code, 400)
        self.assertEqual(again.data['detail'], 'You have already reviewed this deal.')
        # Another deal with the same person can be reviewed as well.
        self.assertEqual(self.review(self.other, self.make_deal()).status_code, 201)
        self.assertEqual(Review.objects.count(), 2)

    def test_only_finished_deals(self):
        for status in ['pending', 'accepted', 'rejected', 'cancelled']:
            response = self.review(self.user, self.make_deal(status))
            self.assertEqual(response.status_code, 400, status)
            self.assertIn('after the deal is finished', response.data['detail'])
        self.assertFalse(Review.objects.exists())

    def test_only_the_two_people_can_review(self):
        stranger = User.objects.create_user('c@example.com', 'c@example.com', 'x-pass-123')
        self.assertEqual(self.review(stranger).status_code, 404)
        self.assertEqual(self.review(None).status_code, 401)
        self.assertFalse(Review.objects.exists())

    def test_bad_values_are_refused(self):
        for changes in [{'rating': 0}, {'rating': 6}, {'rating': 4.5}, {'rating': None},
                        {'comment': 'x' * 501}, {'request': 'abc'}]:
            self.assertEqual(self.review(self.user, **changes).status_code, 400, changes)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Review.objects.create(item_request=self.deal, reviewer=self.user,
                                  reviewed_user=self.other, rating=6)

    def test_everybody_can_read_the_average_and_reviews(self):
        self.review(self.other, rating=5, comment='First')
        self.review(self.other, self.make_deal(), rating=4, comment='Second')
        self.review(self.other, self.make_deal(), rating=4, comment='Third')
        self.client.force_authenticate(None)
        with self.assertNumQueries(2):
            response = self.about(self.user)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['name'], 'Asha')
        self.assertEqual(response.data['average_rating'], 4.3)
        self.assertEqual(
            [review['comment'] for review in response.data['reviews']],
            ['Third', 'Second', 'First'],
        )
        # No email address, and nothing about the deal itself.
        self.assertEqual(
            set(response.data['reviews'][0]),
            {'id', 'rating', 'comment', 'reviewer_name', 'created_at'},
        )
        self.assertNotContains(response, '@example.com')

    def test_person_without_reviews(self):
        response = self.about(self.user)
        self.assertIsNone(response.data['average_rating'])
        self.assertEqual(response.data['reviews'], [])
        self.assertEqual(self.client.get(self.url, {'user': 99999}).status_code, 404)
        self.assertEqual(self.client.get(self.url).status_code, 400)

    def test_my_reviews(self):
        self.assertEqual(self.client.get(f'{self.url}mine/').status_code, 401)
        self.review(self.user)
        self.review(self.other)
        mine = self.client.get(f'{self.url}mine/').data
        self.assertEqual([review['request'] for review in mine], [self.deal.id])
        self.assertEqual(Review.objects.get(pk=mine[0]['id']).reviewer, self.other)
