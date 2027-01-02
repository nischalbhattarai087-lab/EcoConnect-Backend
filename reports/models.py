from django.conf import settings
from django.db import models

from items.models import Item


class Report(models.Model):
    """A user tells the admins about a bad listing or a bad person."""

    REASONS = [('scam', 'Scam or fraud'), ('prohibited', 'Prohibited item'),
               ('misleading', 'Wrong or misleading information'),
               ('abuse', 'Rude or unsafe behaviour'), ('other', 'Something else')]
    STATUSES = [('open', 'Open'), ('resolved', 'Resolved'), ('dismissed', 'Dismissed')]

    reporter = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                 related_name='reports_sent')
    # Always filled in. For a reported listing this is its owner.
    reported_user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                      related_name='reports_received')
    # Empty when the report is about the person. The title stays when the owner
    # deletes the listing.
    item = models.ForeignKey(Item, on_delete=models.SET_NULL, blank=True, null=True,
                             related_name='reports')
    item_title = models.CharField(max_length=150, blank=True, default='')
    reason = models.CharField(max_length=12, choices=REASONS)
    details = models.CharField(max_length=500, blank=True, default='')
    status = models.CharField(max_length=10, choices=STATUSES, default='open')
    handled_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                                   blank=True, null=True, related_name='+')
    handled_at = models.DateTimeField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-id']

    def __str__(self):
        return f'Report {self.pk}: {self.get_reason_display()}'
