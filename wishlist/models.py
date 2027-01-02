from django.conf import settings
from django.db import models

from items.models import Category, Item


class Wish(models.Model):
    """Something a person is looking for.

    The matching items are not stored. They are searched for every time, so an
    item that is edited, hidden, reserved or deleted is always handled right.
    """

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name='wishes')
    search = models.CharField(max_length=100, blank=True, default='')
    category = models.ForeignKey(Category, on_delete=models.CASCADE, related_name='wishes',
                                 null=True, blank=True)
    # Empty means any type.
    listing_type = models.CharField(max_length=10, choices=Item.LISTING_TYPES, blank=True,
                                    default='')
    max_price = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    # Items with a higher id are new to the user.
    last_seen_item = models.PositiveBigIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'wishlists'
        ordering = ['-id']
        verbose_name_plural = 'wishes'

    def __str__(self):
        return self.search or f'Anything in {self.category}'
