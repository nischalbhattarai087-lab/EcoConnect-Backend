import uuid
from zoneinfo import ZoneInfo

from django.conf import settings
from django.db import models, transaction
from django.db.models.signals import post_delete
from django.dispatch import receiver
from django.utils import timezone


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
    # Set by an admin. Only the owner can still see a hidden item.
    is_hidden = models.BooleanField('hidden by an admin', default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.title


# Borrowing dates are days in Nepal, while the server itself runs on UTC.
NEPAL = ZoneInfo('Asia/Kathmandu')


def today_in_nepal():
    return timezone.localdate(timezone=NEPAL)


class ItemRequest(models.Model):
    """Someone asking the owner for an item.

    Only requests to borrow have dates. An accepted one stays accepted while
    the item is lent out, and is completed when the item comes back.

    Only requests to exchange have an offered item, which belongs to the
    requester.

    The listing type is a copy, so the history stays right when the owner lists
    the item under another type later.
    """

    STATUSES = [('pending', 'Pending'), ('accepted', 'Accepted'),
                ('rejected', 'Rejected'), ('cancelled', 'Cancelled'),
                ('completed', 'Completed')]
    OPEN_STATUSES = ['pending', 'accepted']

    item = models.ForeignKey(Item, on_delete=models.CASCADE, related_name='requests')
    requester = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                  related_name='item_requests')
    offered_item = models.ForeignKey(Item, on_delete=models.SET_NULL, blank=True, null=True,
                                     related_name='offers')
    listing_type = models.CharField(max_length=10, choices=Item.LISTING_TYPES)
    message = models.CharField(max_length=500, blank=True, default='')
    status = models.CharField(max_length=10, choices=STATUSES, default='pending')
    start_date = models.DateField(blank=True, null=True)
    return_date = models.DateField(blank=True, null=True)
    handed_over_at = models.DateTimeField(blank=True, null=True)
    returned_at = models.DateTimeField(blank=True, null=True)
    # Empty on requests that were completed before this field existed.
    completed_at = models.DateTimeField(blank=True, null=True)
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

    @property
    def is_lent_out(self) -> bool:
        return self.handed_over_at is not None and self.returned_at is None

    @property
    def is_late(self) -> bool:
        return (
            self.is_lent_out
            and self.return_date is not None
            and self.return_date < today_in_nepal()
        )

    def __str__(self):
        return f'Request {self.pk} for item {self.item_id} ({self.status})'


class HandoverQR(models.Model):
    """The code the requester shows at the meetup and the owner scans.

    Only a hash is kept, so nobody can read a working code in the database.
    """

    item_request = models.OneToOneField(ItemRequest, on_delete=models.CASCADE,
                                        related_name='handover_qr')
    code_hash = models.CharField(max_length=64)
    created_at = models.DateTimeField(default=timezone.now)
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'handover_qr'
        verbose_name = 'handover QR code'

    def __str__(self):
        return f'QR code of request {self.item_request_id}'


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
