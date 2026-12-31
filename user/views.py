import logging
import secrets
import time
from datetime import timedelta

from django.contrib.auth import get_user_model, password_validation
from django.contrib.auth.hashers import check_password, make_password
from django.core.cache import cache
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import generics, status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.views import TokenObtainPairView

from utils.email_sender import send_password_reset_otp_email

from .models import PasswordResetOTP
from .serializers import (
    APIResponseSerializer,
    EmailTokenObtainPairSerializer,
    ForgotPasswordSerializer,
    OTPResponseSerializer,
    RegisterSerializer,
    ResetPasswordSerializer,
    UserSerializer,
    VerifyOTPSerializer,
)

User = get_user_model()
logger = logging.getLogger(__name__)

FORGOT_PASSWORD_MESSAGE = (
    'If your email is registered, a verification code has been sent.'
)
OTP_EXPIRY_MINUTES = 5
OTP_MAX_ATTEMPTS = 5
RESEND_COOLDOWN_SECONDS = 60
RESET_TOKEN_EXPIRY_MINUTES = 2


def serializer_error_response(serializer):
    """Return a consistent error payload for invalid serializer input."""
    message = 'Invalid request.'
    for field_errors in serializer.errors.values():
        if isinstance(field_errors, (list, tuple)) and field_errors:
            message = str(field_errors[0])
        else:
            message = str(field_errors)
        break
    return Response(
        {
            'success': False,
            'message': message,
            'errors': serializer.errors,
        },
        status=status.HTTP_400_BAD_REQUEST,
    )


@extend_schema(tags=['Authentication'], summary='Register a new user')
class RegisterView(generics.CreateAPIView):
    queryset = User.objects.all()
    serializer_class = RegisterSerializer
    permission_classes = [AllowAny]


@extend_schema(tags=['Authentication'], summary='Log in with email and password')
class EmailTokenObtainPairView(TokenObtainPairView):
    serializer_class = EmailTokenObtainPairSerializer


@extend_schema(tags=['Profile'])
class MeView(generics.RetrieveUpdateAPIView):
    serializer_class = UserSerializer
    permission_classes = [IsAuthenticated]

    def get_object(self):
        return self.request.user


@extend_schema(tags=['Authentication'])
class ForgotPasswordView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'forgot_password'

    @extend_schema(
        summary='Request a password reset OTP',
        request=ForgotPasswordSerializer,
        responses={200: APIResponseSerializer},
    )
    def post(self, request):
        serializer = ForgotPasswordSerializer(data=request.data)
        if not serializer.is_valid():
            return serializer_error_response(serializer)
        email = serializer.validated_data['email']

        cooldown_key = f'password-reset-cooldown:{email}'
        now = time.time()
        last_request = cache.get(cooldown_key)
        if last_request is not None:
            remaining = max(
                1, int(RESEND_COOLDOWN_SECONDS - (now - last_request))
            )
            return Response(
                {
                    'success': False,
                    'message': (
                        f'Please wait {remaining} seconds before requesting '
                        'a new OTP.'
                    ),
                },
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )
        cache.set(cooldown_key, now, timeout=RESEND_COOLDOWN_SECONDS)

        user = User.objects.filter(email__iexact=email).first()
        if user is not None:
            PasswordResetOTP.objects.filter(user=user).update(
                is_used=True,
                reset_token_hash='',
                reset_token_expires_at=None,
            )
            otp = str(secrets.randbelow(900000) + 100000)
            otp_record = PasswordResetOTP.objects.create(
                user=user,
                otp_hash=make_password(otp),
                expires_at=timezone.now()
                + timedelta(minutes=OTP_EXPIRY_MINUTES),
            )
            try:
                send_password_reset_otp_email(user, otp)
            except Exception:
                logger.exception(
                    'Failed to send password reset OTP email to %s',
                    user.email,
                )
                otp_record.is_used = True
                otp_record.save(update_fields=['is_used'])
                return Response(
                    {
                        'success': False,
                        'message': 'Unable to send OTP. Please try again.',
                    },
                    status=status.HTTP_503_SERVICE_UNAVAILABLE,
                )

        return Response(
            {
                'success': True,
                'message': FORGOT_PASSWORD_MESSAGE,
            },
            status=status.HTTP_200_OK,
        )


@extend_schema(tags=['Authentication'])
class VerifyOTPView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'verify_otp'

    @extend_schema(
        summary='Verify a password reset OTP',
        request=VerifyOTPSerializer,
        responses={200: OTPResponseSerializer},
    )
    def post(self, request):
        serializer = VerifyOTPSerializer(data=request.data)
        if not serializer.is_valid():
            return serializer_error_response(serializer)
        email = serializer.validated_data['email']
        otp = serializer.validated_data['otp']

        with transaction.atomic():
            user = (
                User.objects.select_for_update()
                .filter(email__iexact=email)
                .first()
            )
            otp_obj = (
                PasswordResetOTP.objects.select_for_update()
                .filter(user=user, is_used=False)
                .order_by('-created_at')
                .first()
                if user is not None
                else None
            )

            if otp_obj is None:
                return Response(
                    {
                        'success': False,
                        'message': 'Invalid or expired OTP.',
                        'code': 'otp_invalid',
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            if otp_obj.expires_at <= timezone.now():
                return Response(
                    {
                        'success': False,
                        'message': 'OTP expired. Request a new OTP.',
                        'code': 'otp_expired',
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            if otp_obj.attempts >= OTP_MAX_ATTEMPTS:
                return Response(
                    {
                        'success': False,
                        'message': 'Too many attempts. Request a new OTP.',
                        'code': 'otp_locked',
                        'attempts_left': 0,
                    },
                    status=status.HTTP_429_TOO_MANY_REQUESTS,
                )

            if not check_password(otp, otp_obj.otp_hash):
                otp_obj.attempts += 1
                otp_obj.save(update_fields=['attempts'])
                attempts_left = max(0, OTP_MAX_ATTEMPTS - otp_obj.attempts)
                return Response(
                    {
                        'success': False,
                        'message': 'Incorrect OTP.',
                        'code': 'otp_invalid',
                        'attempts_left': attempts_left,
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            reset_token = secrets.token_urlsafe(32)
            otp_obj.is_used = True
            otp_obj.reset_token_hash = make_password(reset_token)
            otp_obj.reset_token_expires_at = timezone.now() + timedelta(
                minutes=RESET_TOKEN_EXPIRY_MINUTES
            )
            otp_obj.save(
                update_fields=[
                    'is_used',
                    'reset_token_hash',
                    'reset_token_expires_at',
                ]
            )

        return Response(
            {
                'success': True,
                'message': 'OTP verified successfully.',
                'reset_token': reset_token,
            },
            status=status.HTTP_200_OK,
        )


@extend_schema(tags=['Authentication'])
class ResetPasswordView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'reset_password'

    @extend_schema(
        summary='Reset password using reset token',
        request=ResetPasswordSerializer,
        responses={200: APIResponseSerializer},
    )
    def post(self, request):
        serializer = ResetPasswordSerializer(data=request.data)
        if not serializer.is_valid():
            return serializer_error_response(serializer)
        data = serializer.validated_data

        with transaction.atomic():
            user = (
                User.objects.select_for_update()
                .filter(email__iexact=data['email'])
                .first()
            )
            token_record = (
                PasswordResetOTP.objects.select_for_update()
                .filter(user=user)
                .exclude(reset_token_hash='')
                .order_by('-created_at')
                .first()
                if user is not None
                else None
            )

            if token_record is None:
                return Response(
                    {
                        'success': False,
                        'message': 'Invalid reset token.',
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            if (
                not token_record.reset_token_expires_at
                or timezone.now() > token_record.reset_token_expires_at
            ):
                return Response(
                    {
                        'success': False,
                        'message': 'Reset token expired.',
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            if not check_password(
                data['reset_token'], token_record.reset_token_hash
            ):
                return Response(
                    {
                        'success': False,
                        'message': 'Invalid reset token.',
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            try:
                password_validation.validate_password(
                    data['password'], user=user
                )
            except DjangoValidationError as exc:
                return Response(
                    {
                        'success': False,
                        'message': ' '.join(exc.messages),
                        'errors': list(exc.messages),
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            user.set_password(data['password'])
            user.save(update_fields=['password'])

            PasswordResetOTP.objects.filter(user=user).update(
                is_used=True,
                reset_token_hash='',
                reset_token_expires_at=None,
            )

        return Response(
            {
                'success': True,
                'message': 'Password changed successfully. Please login.',
            },
            status=status.HTTP_200_OK,
        )
