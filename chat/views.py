from django.db import transaction
from django.db.models import Count, Max, Q
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from items.models import ItemRequest
from items.request_rules import requests_of

from .models import Message
from .serializers import (
    ChatSerializer,
    MarkReadSerializer,
    MessageFilterSerializer,
    MessagePageSerializer,
    MessageSerializer,
    UnreadSerializer,
)

PAGE_SIZE = 50
# After a deal people may still need to talk, for example about a problem.
CLOSED_STATUSES = ['rejected', 'cancelled']


@extend_schema(tags=['Chat'])
class ChatViewSet(viewsets.GenericViewSet):
    """Every request for an item has its own chat, with the same id."""

    serializer_class = MessageSerializer
    permission_classes = [IsAuthenticated]
    lookup_value_regex = r'\d+'

    def get_queryset(self):
        # Anybody else gets "not found".
        return requests_of(self.request.user)

    @extend_schema(
        summary="List the user's chats, the latest message first",
        responses=ChatSerializer(many=True),
    )
    def list(self, request):
        unread = Q(chat_messages__read_at=None) & ~Q(chat_messages__sender=request.user)
        chats = list(
            self.get_queryset()
            .annotate(
                last_message_id=Max('chat_messages'),
                unread_count=Count('chat_messages', filter=unread),
            )
            .exclude(last_message_id=None)
            .order_by('-last_message_id')
        )
        messages = Message.objects.in_bulk([chat.last_message_id for chat in chats])
        data = [
            {
                'request': chat,
                'last_message': messages[chat.last_message_id],
                'unread_count': chat.unread_count,
            }
            for chat in chats if chat.last_message_id in messages
        ]
        return Response(
            ChatSerializer(data, many=True, context=self.get_serializer_context()).data
        )

    @extend_schema(summary='Count all unread messages', responses=UnreadSerializer)
    @action(detail=False)
    def unread(self, request):
        user = request.user
        count = (
            Message.objects.filter(read_at=None)
            .filter(Q(item_request__requester=user) | Q(item_request__item__owner=user))
            .exclude(sender=user)
            .count()
        )
        return Response({'unread_count': count})

    @extend_schema(
        summary='Read messages: the newest ones, or those after or before a message',
        parameters=[MessageFilterSerializer],
        responses=MessagePageSerializer,
    )
    @action(detail=True)
    def messages(self, request, pk=None):
        chat = self.get_object()
        params = MessageFilterSerializer(data=request.query_params)
        params.is_valid(raise_exception=True)
        after, before = (params.validated_data.get(key) for key in ('after', 'before'))

        queryset = chat.chat_messages.all()
        if after is not None:
            page = list(queryset.filter(id__gt=after).order_by('id')[:PAGE_SIZE + 1])
        else:
            if before is not None:
                queryset = queryset.filter(id__lt=before)
            page = list(queryset.order_by('-id')[:PAGE_SIZE + 1])
        has_more = len(page) > PAGE_SIZE
        return Response({
            'messages': self.get_serializer(
                sorted(page[:PAGE_SIZE], key=lambda message: message.id), many=True
            ).data,
            'has_more': has_more,
            'can_write': chat.status not in CLOSED_STATUSES,
        })

    @extend_schema(summary='Send a message', responses={201: MessageSerializer})
    @messages.mapping.post
    def send_message(self, request, pk=None):
        chat = self.get_object()
        data = self.get_serializer(data=request.data)
        data.is_valid(raise_exception=True)
        with transaction.atomic():
            # One message at a time, so a message can never show up with a lower
            # id than one the other person has already loaded.
            locked = ItemRequest.objects.select_for_update().filter(pk=chat.pk).first()
            if locked is None or locked.status in CLOSED_STATUSES:
                raise ValidationError(
                    {'detail': 'This request is closed, so you cannot send messages.'}
                )
            data.save(item_request=locked, sender=request.user)
        return Response(data.data, status=status.HTTP_201_CREATED)

    @extend_schema(
        summary='Mark the messages from the other person as read',
        request=MarkReadSerializer, responses={204: None},
    )
    @action(detail=True, methods=['post'])
    def read(self, request, pk=None):
        chat = self.get_object()
        data = MarkReadSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        (
            chat.chat_messages.filter(read_at=None, id__lte=data.validated_data['up_to'])
            .exclude(sender=request.user)
            .update(read_at=timezone.now())
        )
        return Response(status=status.HTTP_204_NO_CONTENT)
