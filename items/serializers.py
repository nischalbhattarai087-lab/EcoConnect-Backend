from rest_framework import serializers

from .images import MAX_IMAGE_BYTES, MAX_IMAGES_PER_ITEM
from .models import Category, Item, ItemImage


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
            'status', 'images', 'created_at',
        ]
        read_only_fields = ['owner']

    def get_category_name(self, obj) -> str | None:
        return obj.category.name if obj.category else None

    def get_owner_name(self, obj) -> str:
        # The username is the owner's email address, so it must not be shown.
        return obj.owner.first_name or 'EcoConnect user'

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
