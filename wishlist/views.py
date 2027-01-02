from django.db.models import Max
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from items.filters import ItemPagination
from items.models import Item
from items.serializers import ItemSerializer

from .matching import add_counts, count_new_items, fits, items_to_match
from .models import Wish
from .serializers import NewMatchesSerializer, SeenSerializer, WishSerializer

MAX_WISHES = 20


@extend_schema(tags=['Wishlist'])
class WishViewSet(mixins.DestroyModelMixin, viewsets.GenericViewSet):
    """What the logged-in user is looking for, and the items that fit."""

    queryset = Wish.objects.select_related('category')
    serializer_class = WishSerializer
    permission_classes = [IsAuthenticated]
    lookup_value_regex = r'\d+'

    def get_queryset(self):
        # Anybody else gets "not found".
        return super().get_queryset().filter(user=self.request.user)

    @extend_schema(summary="List the user's wishes, the latest first",
                   responses=WishSerializer(many=True))
    def list(self, request):
        wishes = add_counts(request.user, list(self.get_queryset()))
        return Response(self.get_serializer(wishes, many=True).data)

    @extend_schema(summary='Add a wish', responses={201: WishSerializer})
    def create(self, request):
        data = self.get_serializer(data=request.data)
        data.is_valid(raise_exception=True)
        values = data.validated_data
        wishes = self.get_queryset()
        same = {**values, 'search__iexact': values['search']}
        del same['search']
        if wishes.filter(**same).exists():
            raise ValidationError({'detail': 'This is already on your wishlist.'})
        if wishes.count() >= MAX_WISHES:
            raise ValidationError(
                {'detail': f'You can have at most {MAX_WISHES} wishes. Delete one first.'}
            )
        # Items that are already there are matches, but they are not news.
        newest = Item.objects.aggregate(newest=Max('id'))['newest'] or 0
        wish = data.save(user=request.user, last_seen_item=newest)
        add_counts(request.user, [wish])
        return Response(self.get_serializer(wish).data, status=status.HTTP_201_CREATED)

    @extend_schema(
        summary='List the items that fit a wish, the latest first',
        parameters=[OpenApiParameter('page', OpenApiTypes.INT)],
        responses=ItemSerializer(many=True),
    )
    @action(detail=True, pagination_class=ItemPagination)
    def matches(self, request, pk=None):
        items = (
            items_to_match(request.user).filter(fits(self.get_object()))
            .select_related('owner', 'category').prefetch_related('images')
            .order_by('-id')
        )
        page = ItemSerializer(
            self.paginate_queryset(items), many=True, context=self.get_serializer_context()
        )
        return self.get_paginated_response(page.data)

    @extend_schema(summary='Mark the matching items as seen',
                   request=SeenSerializer, responses={204: None})
    @action(detail=True, methods=['post'])
    def seen(self, request, pk=None):
        wish = self.get_object()
        data = SeenSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        up_to = data.validated_data['up_to']
        # An old answer that arrives late must not make items new again.
        Wish.objects.filter(pk=wish.pk, last_seen_item__lt=up_to).update(last_seen_item=up_to)
        return Response(status=status.HTTP_204_NO_CONTENT)

    @extend_schema(summary='Count the new items for all wishes together',
                   responses=NewMatchesSerializer)
    @action(detail=False)
    def new(self, request):
        return Response({'new_count': count_new_items(request.user)})
