from django.contrib.auth import get_user_model
from rest_framework import serializers

from items.models import Item

from .models import Report


class ReportCreateSerializer(serializers.Serializer):
    item = serializers.PrimaryKeyRelatedField(
        queryset=Item.objects.all(), required=False, help_text='The listing to report.',
    )
    user = serializers.PrimaryKeyRelatedField(
        queryset=get_user_model().objects.all(), required=False,
        help_text='The person to report, instead of a listing.',
    )
    reason = serializers.ChoiceField(choices=Report.REASONS)
    details = serializers.CharField(
        required=False, allow_blank=True, default='', max_length=500,
    )

    def validate(self, data):
        if ('item' in data) == ('user' in data):
            raise serializers.ValidationError('Choose one listing or one person to report.')
        return data


class ReportSerializer(serializers.ModelSerializer):
    class Meta:
        model = Report
        fields = ['id', 'item', 'reported_user', 'reason', 'details', 'created_at']
        read_only_fields = fields
