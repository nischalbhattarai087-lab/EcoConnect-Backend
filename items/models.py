import uuid

from django.conf import settings
from django.db import models, transaction
from django.db.models.signals import post_delete
from django.dispatch import receiver


class Category(models.Model):
    name = models.CharField(max_length=50, unique=True)

    class Meta:
        ordering = ['name']
        verbose_name_plural = 'categories'

    def __str__(self):
        return self.name


class Item(models.Model):
    LISTING_TYPES = [('sell', 'Sell'), ('borrow', 'Borrow'),
                     ('exchange', 'Exchange'), ('donate', 'Donate')]
    CONDITIONS = [('new', 'New'), ('like_new', 'Like new'),
                  ('good', 'Good'), ('fair', 'Fair')]
    STATUSES = [('available', 'Available'), ('reserved', 'Reserved'),
                ('completed', 'Completed')]

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='items')
    # Category and condition are empty only on items created before they existed.
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name='items',
                                 null=True, blank=True)
    title = models.CharField(max_length=150)
    description = models.TextField(blank=True)
    price = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    listing_type = models.CharField(max_length=10, choices=LISTING_TYPES)
    condition = models.CharField(max_length=10, choices=CONDITIONS, blank=True, default='')
    location = models.CharField(max_length=100, blank=True, default='')
    status = models.CharField(max_length=10, choices=STATUSES, default='available')
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.title


class ItemRequest(models.Model):
    """Someone asking the owner for an item."""

    STATUSES = [('pending', 'Pending'), ('accepted', 'Accepted'),
                ('rejected', 'Rejected'), ('cancelled', 'Cancelled'),
                ('completed', 'Completed')]
    OPEN_STATUSES = ['pending', 'accepted']

    item = models.ForeignKey(Item, on_delete=models.CASCADE, related_name='requests')
    requester = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                  related_name='item_requests')
    message = models.CharField(max_length=500, blank=True, default='')
    status = models.CharField(max_length=10, choices=STATUSES, default='pending')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-id']
        constraints = [
            models.UniqueConstraint(
                fields=['item', 'requester'],
                condition=models.Q(status__in=['pending', 'accepted']),
                name='one_open_request_per_person',
            ),
            models.UniqueConstraint(
                fields=['item'],
                condition=models.Q(status='accepted'),
                name='one_accepted_request_per_item',
            ),
        ]

    def __str__(self):
        return f'Request {self.pk} for item {self.item_id} ({self.status})'


def item_image_path(instance, filename):
    """Random names stop uploads overwriting each other or leaking file names."""
    return f'items/{uuid.uuid4().hex}.jpg'


class ItemImage(models.Model):
    item = models.ForeignKey(Item, on_delete=models.CASCADE, related_name='images')
    image = models.ImageField(upload_to=item_image_path)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['id']

    def __str__(self):
        return f'Photo {self.pk} of item {self.item_id}'


@receiver(post_delete, sender=ItemImage)
def delete_image_file(sender, instance, **kwargs):
    """Remove the file once the database row is really gone."""
    name, storage = instance.image.name, instance.image.storage
    if name:
        transaction.on_commit(lambda: storage.delete(name))
