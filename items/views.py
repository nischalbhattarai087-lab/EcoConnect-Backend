from django.db import transaction
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema, extend_schema_view
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import IsAuthenticated, IsAuthenticatedOrReadOnly
from rest_framework.response import Response

from .filters import ItemFilterSerializer, ItemPagination, filter_items
from .images import MAX_IMAGES_PER_ITEM, clean_photo
from .models import Category, Item, ItemImage
from .permissions import IsOwnerOrReadOnly
from .serializers import (
    CategorySerializer,
    ItemImageSerializer,
    ItemImageUploadSerializer,
    ItemSerializer,
)


@extend_schema(tags=['Categories'])
class CategoryViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Category.objects.all()
    serializer_class = CategorySerializer


@extend_schema(tags=['Items'])
@extend_schema_view(list=extend_schema(
    summary='Search and filter the public feed',
    parameters=[ItemFilterSerializer],
))
class ItemViewSet(viewsets.ModelViewSet):
    queryset = (
        Item.objects.select_related('owner', 'category')
        .prefetch_related('images')
        .order_by('-created_at')
    )
    serializer_class = ItemSerializer
    permission_classes = [IsAuthenticatedOrReadOnly, IsOwnerOrReadOnly]
    pagination_class = ItemPagination

    def get_queryset(self):
        queryset = super().get_queryset()
        if self.action == 'list':
            # Finished items stay in My Listings but leave the public feed.
            return filter_items(
                queryset.exclude(status='completed'), self.request.query_params
            )
        return queryset

    def perform_create(self, serializer):
        serializer.save(owner=self.request.user)

    @extend_schema(summary="List the logged-in user's own items",
                   responses=ItemSerializer(many=True))
    @action(detail=False, permission_classes=[IsAuthenticated], pagination_class=None)
    def mine(self, request):
        items = self.get_queryset().filter(owner=request.user)
        return Response(self.get_serializer(items, many=True).data)

    @extend_schema(
        summary='Add photos to an item',
        request={'multipart/form-data': ItemImageUploadSerializer},
        responses={201: ItemImageSerializer(many=True)},
    )
    @action(detail=True, methods=['post'], url_path='images', parser_classes=[MultiPartParser])
    def add_images(self, request, pk=None):
        item = self.get_object()
        upload = ItemImageUploadSerializer(data=request.data)
        upload.is_valid(raise_exception=True)
        photos = [clean_photo(image) for image in upload.validated_data['images']]

        with transaction.atomic():
            # Lock the item so two uploads at once cannot pass the limit.
            Item.objects.select_for_update().get(pk=item.pk)
            if ItemImage.objects.filter(item=item).count() + len(photos) > MAX_IMAGES_PER_ITEM:
                raise ValidationError(
                    {'images': [f'An item can have at most {MAX_IMAGES_PER_ITEM} photos.']}
                )
            images = [ItemImage.objects.create(item=item, image=photo) for photo in photos]

        serializer = ItemImageSerializer(
            images, many=True, context=self.get_serializer_context()
        )
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    @extend_schema(summary='Delete one photo from an item', responses={204: None})
    @action(detail=True, methods=['delete'], url_path=r'images/(?P<image_id>\d+)')
    def delete_image(self, request, pk=None, image_id=None):
        item = self.get_object()
        get_object_or_404(ItemImage, pk=image_id, item=item).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
