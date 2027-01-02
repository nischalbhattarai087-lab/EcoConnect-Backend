from django.conf import settings
from django.db import models

from items.models import ItemRequest


class Review(models.Model):
    """What one person thought of the other after a finished deal."""

    item_request = models.ForeignKey(ItemRequest, on_delete=models.CASCADE,
                                     related_name='reviews')
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                 related_name='reviews_written')
    reviewed_user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                      related_name='reviews_received')
    rating = models.PositiveSmallIntegerField()
    comment = models.CharField(max_length=500, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-id']
        constraints = [
            models.UniqueConstraint(
                fields=['item_request', 'reviewer'], name='one_review_per_person_and_deal',
            ),
            models.CheckConstraint(
                condition=models.Q(rating__gte=1, rating__lte=5), name='rating_from_1_to_5',
            ),
        ]

    def __str__(self):
        return f'Review {self.pk}: {self.rating} stars'
