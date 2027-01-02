"""Search, filters, sorting and pages for the public item feed."""
from django.db.models import F, Q
from rest_framework import serializers
from rest_framework.pagination import PageNumberPagination

from .models import Category, Item

# The id comes last so items with equal values keep one fixed order. Without it
# an item could appear on two pages, or on none.
SORT_ORDERS = {
    'newest': ['-created_at', '-id'],
    'price_low': [F('price').asc(nulls_last=True), '-created_at', '-id'],
    'price_high': [F('price').desc(nulls_last=True), '-created_at', '-id'],
}


class ItemPagination(PageNumberPagination):
    page_size = 20


class ItemFilterSerializer(serializers.Serializer):
    """Checks the query parameters of GET /api/items/."""

    search = serializers.CharField(
        required=False, allow_blank=True, max_length=100,
        help_text='Every word must be in the title or description.',
    )
    listing_type = serializers.ChoiceField(choices=Item.LISTING_TYPES, required=False)
    category = serializers.PrimaryKeyRelatedField(
        queryset=Category.objects.all(), required=False,
    )
    condition = serializers.ChoiceField(choices=Item.CONDITIONS, required=False)
    location = serializers.CharField(required=False, allow_blank=True, max_length=100)
    min_price = serializers.DecimalField(
        max_digits=10, decimal_places=2, min_value=0, required=False,
        help_text='Items without a price are left out.',
    )
    max_price = serializers.DecimalField(
        max_digits=10, decimal_places=2, min_value=0, required=False,
        help_text='Items without a price are left out.',
    )
    sort = serializers.ChoiceField(choices=list(SORT_ORDERS), default='newest')

    def validate(self, data):
        if 'min_price' in data and 'max_price' in data and data['min_price'] > data['max_price']:
            raise serializers.ValidationError(
                {'min_price': ['The lowest price must not be above the highest price.']}
            )
        return data


def contains_words(text) -> Q:
    """Every word must be in the title or description."""
    rule = Q()
    for word in text.split():
        rule &= Q(title__icontains=word) | Q(description__icontains=word)
    return rule


def filter_items(queryset, params):
    """Apply the query parameters. Bad values raise a 400 error."""
    checked = ItemFilterSerializer(data=params)
    checked.is_valid(raise_exception=True)
    values = checked.validated_data

    queryset = queryset.filter(contains_words(values.get('search', '')))
    if values.get('location'):
        queryset = queryset.filter(location__icontains=values['location'])

    lookups = {
        'listing_type': 'listing_type',
        'category': 'category',
        'condition': 'condition',
        'min_price': 'price__gte',
        'max_price': 'price__lte',
    }
    queryset = queryset.filter(
        **{lookup: values[name] for name, lookup in lookups.items() if name in values}
    )
    return queryset.order_by(*SORT_ORDERS[values['sort']])
