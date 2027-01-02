from rest_framework import serializers

from items.serializers import ItemRequestSerializer

from .models import Message

MAX_ID = 2**63 - 1


class MessageSerializer(serializers.ModelSerializer):
    is_mine = serializers.SerializerMethodField()

    class Meta:
        model = Message
        fields = ['id', 'text', 'is_mine', 'created_at']
        read_only_fields = ['created_at']

    def get_is_mine(self, obj) -> bool:
        return obj.sender_id == self.context['request'].user.id


class MessagePageSerializer(serializers.Serializer):
    messages = MessageSerializer(many=True, help_text='The oldest message first.')
    has_more = serializers.BooleanField()
    can_write = serializers.BooleanField()


class MessageFilterSerializer(serializers.Serializer):
    after = serializers.IntegerField(
        required=False, min_value=0, max_value=MAX_ID,
        help_text='Show only messages newer than this one.',
    )
    before = serializers.IntegerField(
        required=False, min_value=1, max_value=MAX_ID,
        help_text='Show only messages older than this one.',
    )

    def validate(self, attrs):
        if 'after' in attrs and 'before' in attrs:
            raise serializers.ValidationError('Use only one of after and before.')
        return attrs


class MarkReadSerializer(serializers.Serializer):
    up_to = serializers.IntegerField(
        min_value=1, max_value=MAX_ID, help_text='The newest message the user has seen.',
    )


class ChatSerializer(serializers.Serializer):
    request = ItemRequestSerializer()
    last_message = MessageSerializer()
    unread_count = serializers.IntegerField()


class UnreadSerializer(serializers.Serializer):
    unread_count = serializers.IntegerField()
