from rest_framework import serializers

from items.serializers import public_name

from .models import Review

MAX_ID = 2**63 - 1


class ReviewSerializer(serializers.ModelSerializer):
    """Everybody can read this, so it does not tell which deal it is about."""

    reviewer_name = serializers.SerializerMethodField()

    class Meta:
        model = Review
        fields = ['id', 'rating', 'comment', 'reviewer_name', 'created_at']

    def get_reviewer_name(self, obj) -> str:
        return public_name(obj.reviewer)


class MyReviewSerializer(ReviewSerializer):
    request = serializers.IntegerField(source='item_request_id')

    class Meta(ReviewSerializer.Meta):
        fields = ['request', *ReviewSerializer.Meta.fields]


class ReviewCreateSerializer(serializers.Serializer):
    request = serializers.IntegerField(
        min_value=1, max_value=MAX_ID, help_text='The finished deal.',
    )
    rating = serializers.IntegerField(min_value=1, max_value=5)
    comment = serializers.CharField(
        required=False, allow_blank=True, default='', max_length=500,
    )


class ReviewFilterSerializer(serializers.Serializer):
    user = serializers.IntegerField(
        min_value=1, max_value=MAX_ID, help_text='The person the reviews are about.',
    )


class UserReviewsSerializer(serializers.Serializer):
    name = serializers.CharField()
    average_rating = serializers.FloatField(
        allow_null=True, help_text='Empty when nobody reviewed this person yet.',
    )
    reviews = ReviewSerializer(many=True, help_text='The latest first.')
