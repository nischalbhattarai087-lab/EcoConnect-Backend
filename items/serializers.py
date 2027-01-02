from drf_spectacular.utils import extend_schema_serializer
from rest_framework import serializers

from .images import MAX_IMAGE_BYTES, MAX_IMAGES_PER_ITEM
from .models import Category, Item, ItemImage, ItemRequest


class CategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = Category
        fields = ['id', 'name']


class ItemImageSerializer(serializers.ModelSerializer):
    class Meta:
        model = ItemImage
        fields = ['id', 'image']


class ItemImageUploadSerializer(serializers.Serializer):
    images = serializers.ListField(
        child=serializers.ImageField(),
        allow_empty=False,
        max_length=MAX_IMAGES_PER_ITEM,
        error_messages={
            'max_length': f'An item can have at most {MAX_IMAGES_PER_ITEM} photos.',
        },
    )

    def validate_images(self, images):
        if any(image.size > MAX_IMAGE_BYTES for image in images):
            raise serializers.ValidationError('Each photo must be 5 MB or smaller.')
        return images


def public_name(user) -> str:
    # The username is the person's email address, so it must not be shown.
    return user.first_name or 'EcoConnect user'


class ItemSerializer(serializers.ModelSerializer):
    category = serializers.PrimaryKeyRelatedField(queryset=Category.objects.all())
    category_name = serializers.SerializerMethodField()
    owner_name = serializers.SerializerMethodField()
    condition = serializers.ChoiceField(choices=Item.CONDITIONS)
    images = ItemImageSerializer(many=True, read_only=True)

    class Meta:
        model = Item
        fields = [
            'id', 'owner', 'owner_name', 'category', 'category_name', 'title',
            'description', 'price', 'listing_type', 'condition', 'location',
            'status', 'is_hidden', 'images', 'created_at',
        ]
        read_only_fields = ['owner', 'is_hidden']

    def get_category_name(self, obj) -> str | None:
        return obj.category.name if obj.category else None

    def get_owner_name(self, obj) -> str:
        return public_name(obj.owner)

    def validate_price(self, value):
        if value is not None and value < 0:
            raise serializers.ValidationError('Price cannot be negative.')
        return value

    def validate(self, attrs):
        # Skip when neither field changes, so older items can still be updated.
        if self.instance and not {'price', 'listing_type'} & attrs.keys():
            return attrs

        listing_type = attrs.get('listing_type') or self.instance.listing_type
        if listing_type == 'donate':
            if attrs.get('price') is not None:
                raise serializers.ValidationError(
                    {'price': 'Donated items cannot have a price.'}
                )
            attrs['price'] = None
        elif listing_type == 'sell':
            price = attrs.get('price', self.instance.price if self.instance else None)
            if not price:
                raise serializers.ValidationError(
                    {'price': 'Enter a price above 0 for an item you are selling.'}
                )
        return attrs


# The API docs already use the name ItemRequest for the body of an item.
@extend_schema_serializer(component_name='RequestForItem')
class ItemRequestSerializer(serializers.ModelSerializer):
    item = ItemSerializer(read_only=True)
    offered_item = ItemSerializer(read_only=True, allow_null=True)
    requester_name = serializers.SerializerMethodField()
    is_owner = serializers.SerializerMethodField(
        help_text='The logged-in user owns the requested item.',
    )

    class Meta:
        model = ItemRequest
        fields = [
            'id', 'item', 'offered_item', 'requester', 'requester_name',
            'is_owner', 'listing_type', 'message', 'status',
            'start_date', 'return_date', 'handed_over_at', 'returned_at',
            'is_late', 'completed_at', 'created_at',
        ]
        read_only_fields = fields

    def get_requester_name(self, obj) -> str:
        return public_name(obj.requester)

    def get_is_owner(self, obj) -> bool:
        return obj.item.owner_id == self.context['request'].user.id


class ItemRequestCreateSerializer(serializers.Serializer):
    item = serializers.PrimaryKeyRelatedField(queryset=Item.objects.all())
    offered_item = serializers.PrimaryKeyRelatedField(
        queryset=Item.objects.all(), required=False, allow_null=True, default=None,
        help_text="The requester's own item. Needed to exchange, not allowed otherwise.",
    )
    message = serializers.CharField(
        required=False, allow_blank=True, default='', max_length=500,
    )
    start_date = serializers.DateField(
        required=False, allow_null=True, default=None,
        help_text='Needed to borrow an item, not allowed otherwise.',
    )
    return_date = serializers.DateField(
        required=False, allow_null=True, default=None,
        help_text='Needed to borrow an item, not allowed otherwise.',
    )


class HandoverCodeSerializer(serializers.Serializer):
    code = serializers.CharField()
    expires_in = serializers.IntegerField(help_text='Seconds until the code stops working.')


class HandoverSerializer(serializers.Serializer):
    code = serializers.CharField(max_length=20)


class ItemRequestFilterSerializer(serializers.Serializer):
    """Checks the query parameters of the request lists."""

    item = serializers.IntegerField(
        required=False, min_value=1, max_value=2**63 - 1,
        help_text='Show only the requests for this item.',
    )
