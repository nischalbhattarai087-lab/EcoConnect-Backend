from rest_framework import serializers

from items.models import Category, Item

from .models import Wish


class WishSerializer(serializers.ModelSerializer):
    search = serializers.CharField(
        required=False, allow_blank=True, default='', max_length=100,
        help_text='Every word must be in the title or description of an item.',
    )
    category = serializers.PrimaryKeyRelatedField(
        queryset=Category.objects.all(), required=False, allow_null=True, default=None,
    )
    category_name = serializers.CharField(source='category.name', read_only=True, default=None)
    listing_type = serializers.ChoiceField(
        choices=Item.LISTING_TYPES, required=False, allow_blank=True, default='',
        help_text='Empty means any type.',
    )
    max_price = serializers.DecimalField(
        max_digits=10, decimal_places=2, min_value=0, required=False, allow_null=True,
        default=None, help_text='Items without a price always fit.',
    )
    match_count = serializers.IntegerField(read_only=True)
    new_count = serializers.IntegerField(
        read_only=True, help_text='Matching items the user has not seen yet.',
    )

    class Meta:
        model = Wish
        fields = [
            'id', 'search', 'category', 'category_name', 'listing_type', 'max_price',
            'match_count', 'new_count', 'created_at',
        ]

    def validate_search(self, value):
        return ' '.join(value.split())

    def validate(self, attrs):
        if not attrs['search'] and not attrs['category']:
            raise serializers.ValidationError('Enter what you want or choose a category.')
        return attrs


class SeenSerializer(serializers.Serializer):
    up_to = serializers.IntegerField(
        min_value=1, max_value=2**63 - 1, help_text='The newest item the user has seen.',
    )


class NewMatchesSerializer(serializers.Serializer):
    new_count = serializers.IntegerField()
