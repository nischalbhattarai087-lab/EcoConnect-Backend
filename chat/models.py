from django.conf import settings
from django.db import models

from items.models import ItemRequest


class Message(models.Model):
    """One chat message between the owner of an item and the person asking."""

    item_request = models.ForeignKey(ItemRequest, on_delete=models.CASCADE,
                                     related_name='chat_messages')
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                               related_name='chat_messages')
    text = models.CharField(max_length=1000)
    created_at = models.DateTimeField(auto_now_add=True)
    # Empty until the other person opens the chat.
    read_at = models.DateTimeField(blank=True, null=True)

    class Meta:
        ordering = ['id']

    def __str__(self):
        return f'Message {self.pk} in request {self.item_request_id}'
