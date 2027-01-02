from django.db import transaction
from django.db.models import Q
from django.db.models.functions import Coalesce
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
from .models import Category, Item, ItemImage, ItemRequest
from .permissions import IsOwnerOrReadOnly
from .request_rules import (
    accept_request,
    cancel_request,
    check_item_delete,
    check_item_status_change,
    check_listing_type_change,
    create_request,
    donate_item,
    exchange_items,
    hand_over_item,
    lock_item,
    reject_request,
    return_item,
)
from .serializers import (
    CategorySerializer,
    ItemImageSerializer,
    ItemImageUploadSerializer,
    ItemRequestCreateSerializer,
    ItemRequestFilterSerializer,
    ItemRequestSerializer,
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
    lookup_value_regex = r'\d+'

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

    @transaction.atomic
    def update(self, request, *args, **kwargs):
        # Lock before the item is read, so an edit cannot undo the status set
        # by a request that is accepted at the same moment.
        lock_item(self.kwargs['pk'])
        return super().update(request, *args, **kwargs)

    def perform_update(self, serializer):
        item, changes = serializer.instance, serializer.validated_data
        check_listing_type_change(item, changes.get('listing_type', item.listing_type))
        check_item_status_change(item, changes.get('status', item.status))
        serializer.save()

    @transaction.atomic
    def destroy(self, request, *args, **kwargs):
        lock_item(self.kwargs['pk'])
        return super().destroy(request, *args, **kwargs)

    def perform_destroy(self, instance):
        check_item_delete(instance)
        instance.delete()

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


@extend_schema(tags=['Requests'])
class ItemRequestViewSet(viewsets.GenericViewSet):
    serializer_class = ItemRequestSerializer
    permission_classes = [IsAuthenticated]
    lookup_value_regex = r'\d+'

    def get_queryset(self):
        # Only the two people involved can see that a request exists.
        user = self.request.user
        return (
            ItemRequest.objects.filter(Q(requester=user) | Q(item__owner=user))
            .select_related(
                'requester', 'item__owner', 'item__category',
                'offered_item__owner', 'offered_item__category',
            )
            .prefetch_related('item__images', 'offered_item__images')
        )

    @extend_schema(
        summary='Ask the owner for an item',
        request=ItemRequestCreateSerializer,
        responses={201: ItemRequestSerializer},
    )
    def create(self, request):
        data = ItemRequestCreateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        values = data.validated_data
        offered = values['offered_item']
        item_request = create_request(
            request.user, values['item'].pk, values['message'],
            start_date=values['start_date'], return_date=values['return_date'],
            offered_item_id=offered.pk if offered else None,
        )
        return self._answer(item_request, status.HTTP_201_CREATED)

    @extend_schema(
        summary='List the requests the user sent',
        parameters=[ItemRequestFilterSerializer],
        responses=ItemRequestSerializer(many=True),
    )
    @action(detail=False)
    def sent(self, request):
        return self._list(self.get_queryset().filter(requester=request.user))

    @extend_schema(
        summary="List the requests for the user's own items",
        parameters=[ItemRequestFilterSerializer],
        responses=ItemRequestSerializer(many=True),
    )
    @action(detail=False)
    def received(self, request):
        return self._list(self.get_queryset().filter(item__owner=request.user))

    @extend_schema(
        summary="List the user's finished deals, the latest first",
        parameters=[ItemRequestFilterSerializer],
        responses=ItemRequestSerializer(many=True),
    )
    @action(detail=False)
    def history(self, request):
        return self._list(
            self.get_queryset().filter(status='completed')
            .order_by(Coalesce('completed_at', 'created_at').desc(), '-id')
        )

    @extend_schema(summary='Accept a request and reserve the item', request=None)
    @action(detail=True, methods=['post'])
    def accept(self, request, pk=None):
        return self._answer(accept_request(request.user, self.get_object().pk))

    @extend_schema(summary='Reject a request, also after accepting it', request=None)
    @action(detail=True, methods=['post'])
    def reject(self, request, pk=None):
        return self._answer(reject_request(request.user, self.get_object().pk))

    @extend_schema(summary='Cancel a request the user sent', request=None)
    @action(detail=True, methods=['post'])
    def cancel(self, request, pk=None):
        return self._answer(cancel_request(request.user, self.get_object().pk))

    @extend_schema(summary='Mark a borrowed item as handed over', request=None)
    @action(detail=True, methods=['post'])
    def handover(self, request, pk=None):
        return self._answer(hand_over_item(request.user, self.get_object().pk))

    @extend_schema(summary='Mark a borrowed item as returned', request=None)
    @action(detail=True, methods=['post'])
    def returned(self, request, pk=None):
        return self._answer(return_item(request.user, self.get_object().pk))

    @extend_schema(summary='Mark two items as exchanged', request=None)
    @action(detail=True, methods=['post'])
    def exchanged(self, request, pk=None):
        return self._answer(exchange_items(request.user, self.get_object().pk))

    @extend_schema(summary='Mark a donated item as given away', request=None)
    @action(detail=True, methods=['post'])
    def donated(self, request, pk=None):
        return self._answer(donate_item(request.user, self.get_object().pk))

    def _list(self, queryset):
        params = ItemRequestFilterSerializer(data=self.request.query_params)
        params.is_valid(raise_exception=True)
        if 'item' in params.validated_data:
            queryset = queryset.filter(item=params.validated_data['item'])
        return Response(self.get_serializer(queryset, many=True).data)

    def _answer(self, item_request, status_code=status.HTTP_200_OK):
        fresh = self.get_queryset().get(pk=item_request.pk)
        return Response(self.get_serializer(fresh).data, status=status_code)
