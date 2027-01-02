from django.contrib.auth import get_user_model
from django.db import transaction
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Report
from .serializers import ReportCreateSerializer, ReportSerializer


class ReportView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        tags=['Reports'], summary='Report a listing or a person to the admins',
        request=ReportCreateSerializer, responses={201: ReportSerializer},
    )
    @transaction.atomic
    def post(self, request):
        data = ReportCreateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        values = data.validated_data
        item = values.get('item')
        person = item.owner if item else values['user']
        if person == request.user:
            raise ValidationError({'detail': 'You cannot report yourself.'})
        # One at a time, so pressing the button twice cannot send two reports.
        get_user_model().objects.select_for_update().get(pk=request.user.pk)
        if Report.objects.filter(
            reporter=request.user, reported_user=person, item=item, status='open',
        ).exists():
            raise ValidationError({'detail': 'You have already reported this.'})
        report = Report.objects.create(
            reporter=request.user, reported_user=person, item=item,
            item_title=item.title if item else '',
            reason=values['reason'], details=values['details'],
        )
        return Response(ReportSerializer(report).data, status=status.HTTP_201_CREATED)
