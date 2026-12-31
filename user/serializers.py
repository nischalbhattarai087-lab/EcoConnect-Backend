from django.contrib.auth import get_user_model
from django.contrib.auth.models import update_last_login
from rest_framework import serializers
from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
from rest_framework_simplejwt.settings import api_settings

from .models import Profile

User = get_user_model()


def generate_unique_username(email):
    """Build a unique internal username from the (already lowercased) email."""
    base = email.lower()[:150] or 'user'
    username = base
    counter = 1
    while User.objects.filter(username__iexact=username).exists():
        suffix = str(counter)
        username = f'{base[:150 - len(suffix)]}{suffix}'
        counter += 1
    return username


class RegisterSerializer(serializers.ModelSerializer):
    email = serializers.EmailField(required=True, max_length=254)
    password = serializers.CharField(write_only=True, min_length=8)
    phone = serializers.CharField(write_only=True, required=False, allow_blank=True)
    location = serializers.CharField(write_only=True, required=False, allow_blank=True)

    class Meta:
        model = User
        fields = ('id', 'first_name', 'email', 'password', 'phone', 'location')
        read_only_fields = ('id',)

    def validate_email(self, value):
        email = value.strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise serializers.ValidationError(
                'An account with this email already exists.'
            )
        return email

    def create(self, validated_data):
        phone = validated_data.pop('phone', '')
        location = validated_data.pop('location', '')
        email = validated_data['email'].lower()
        validated_data['email'] = email
        validated_data['username'] = generate_unique_username(email)
        user = User.objects.create_user(**validated_data)
        Profile.objects.create(user=user, phone=phone, location=location)
        return user


class UserSerializer(serializers.ModelSerializer):
    phone = serializers.CharField(required=False, allow_blank=True, max_length=20)
    location = serializers.CharField(required=False, allow_blank=True, max_length=100)
    role = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ('id', 'username', 'first_name', 'email', 'phone', 'location', 'role')
        read_only_fields = ('id', 'username', 'role')
        extra_kwargs = {
            'first_name': {'required': False, 'allow_blank': True},
            'email': {'required': False},
        }

    def get_role(self, obj) -> str:
        return 'admin' if obj.is_staff else 'user'

    def validate_email(self, value):
        email = (value or '').strip().lower()
        if email and User.objects.filter(email__iexact=email).exclude(
            pk=self.instance.pk
        ).exists():
            raise serializers.ValidationError(
                'An account with this email already exists.'
            )
        return email

    def to_representation(self, instance):
        data = super().to_representation(instance)
        profile = getattr(instance, 'profile', None)
        data['phone'] = profile.phone if profile else ''
        data['location'] = profile.location if profile else ''
        return data

    def update(self, instance, validated_data):
        phone = validated_data.pop('phone', None)
        location = validated_data.pop('location', None)

        for field, value in validated_data.items():
            setattr(instance, field, value)
        instance.save()

        profile = getattr(instance, 'profile', None)
        if profile is None:
            profile = Profile.objects.create(user=instance)
        if phone is not None:
            profile.phone = phone
        if location is not None:
            profile.location = location
        profile.save()
        return instance


class EmailTokenObtainPairSerializer(TokenObtainPairSerializer):
    """Login with email + password while keeping JWT response unchanged."""

    username_field = 'email'

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['email'] = serializers.EmailField(write_only=True)

    def validate(self, attrs):
        email = (attrs.get('email') or '').strip().lower()
        password = attrs.get('password') or ''
        user = User.objects.filter(email__iexact=email).first() if email else None

        if user is None:
            # Run a hash anyway so missing accounts take similar time to wrong passwords.
            User().set_password(password)
            raise AuthenticationFailed(
                'Invalid email or password', code='no_active_account'
            )

        if not user.check_password(password) or not user.is_active:
            raise AuthenticationFailed(
                'Invalid email or password', code='no_active_account'
            )

        self.user = user
        refresh = self.get_token(user)
        data = {
            'refresh': str(refresh),
            'access': str(refresh.access_token),
        }
        if api_settings.UPDATE_LAST_LOGIN:
            update_last_login(None, user)
        return data


class ForgotPasswordSerializer(serializers.Serializer):
    email = serializers.EmailField(required=True)

    def validate_email(self, value):
        return value.strip().lower()


class VerifyOTPSerializer(serializers.Serializer):
    email = serializers.EmailField(required=True)
    otp = serializers.RegexField(
        r'^\d{6}$',
        error_messages={'invalid': 'Enter the 6-digit OTP.'},
    )

    def validate_email(self, value):
        return value.strip().lower()


class ResetPasswordSerializer(serializers.Serializer):
    email = serializers.EmailField(required=True)
    reset_token = serializers.CharField(required=True)
    password = serializers.CharField(write_only=True)
    confirm_password = serializers.CharField(write_only=True)

    def validate_email(self, value):
        return value.strip().lower()

    def validate(self, attrs):
        if attrs['password'] != attrs['confirm_password']:
            raise serializers.ValidationError(
                {'confirm_password': 'Passwords do not match.'}
            )
        return attrs


class APIResponseSerializer(serializers.Serializer):
    success = serializers.BooleanField()
    message = serializers.CharField()


class OTPResponseSerializer(serializers.Serializer):
    success = serializers.BooleanField()
    message = serializers.CharField()
    reset_token = serializers.CharField()
