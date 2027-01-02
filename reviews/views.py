from django.contrib.auth import get_user_model
from django.db import transaction
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated, IsAuthenticatedOrReadOnly
from rest_framework.response import Response

from items.models import ItemRequest
from items.request_rules import requests_of
from items.serializers import public_name

from .models import Review
from .serializers import (
    MyReviewSerializer,
    ReviewCreateSerializer,
    ReviewFilterSerializer,
    UserReviewsSerializer,
)


@extend_schema(tags=['Reviews'])
class ReviewViewSet(viewsets.GenericViewSet):
    queryset = Review.objects.select_related('reviewer')
    serializer_class = MyReviewSerializer
    permission_classes = [IsAuthenticatedOrReadOnly]

    @extend_schema(
        summary='Read the reviews about one person',
        parameters=[ReviewFilterSerializer],
        responses=UserReviewsSerializer,
    )
    def list(self, request):
        params = ReviewFilterSerializer(data=request.query_params)
        params.is_valid(raise_exception=True)
        user = get_object_or_404(get_user_model(), pk=params.validated_data['user'])
        reviews = list(self.get_queryset().filter(reviewed_user=user))
        average = None
        if reviews:
            average = round(sum(review.rating for review in reviews) / len(reviews), 1)
        return Response(UserReviewsSerializer({
            'name': public_name(user), 'average_rating': average, 'reviews': reviews,
        }).data)

    @extend_schema(
        summary='Review the other person after a finished deal',
        request=ReviewCreateSerializer, responses={201: MyReviewSerializer},
    )
    def create(self, request):
        data = ReviewCreateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        values = data.validated_data
        # Anybody outside the deal gets "not found".
        deal = get_object_or_404(requests_of(request.user), pk=values['request'])
        if deal.status != 'completed':
            raise ValidationError({'detail': 'You can leave a review after the deal is finished.'})
        is_owner = deal.item.owner_id == request.user.id
        with transaction.atomic():
            # One at a time, so pressing the button twice cannot save two reviews.
            get_object_or_404(ItemRequest.objects.select_for_update(), pk=deal.pk)
            if deal.reviews.filter(reviewer=request.user).exists():
                raise ValidationError({'detail': 'You have already reviewed this deal.'})
            review = Review.objects.create(
                item_request=deal, reviewer=request.user,
                reviewed_user=deal.requester if is_owner else deal.item.owner,
                rating=values['rating'], comment=values['comment'],
            )
        return Response(self.get_serializer(review).data, status=status.HTTP_201_CREATED)

    @extend_schema(
        summary='List the reviews the user wrote', responses=MyReviewSerializer(many=True),
    )
    @action(detail=False, permission_classes=[IsAuthenticated])
    def mine(self, request):
        reviews = self.get_queryset().filter(reviewer=request.user)
        return Response(self.get_serializer(reviews, many=True).data)
