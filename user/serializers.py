from django.contrib.auth import get_user_model
from rest_framework import serializers
from .models import Profile

User = get_user_model()

class RegisterSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, min_length=8)
    phone = serializers.CharField(write_only=True, required=False, allow_blank=True)
    location = serializers.CharField(write_only=True, required=False, allow_blank=True)

    class Meta:
        model = User
        fields = ('id', 'username', 'first_name', 'email', 'password', 'phone', 'location')
        extra_kwargs = {'email': {'required': True}}

    def validate_email(self, value):
        if User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError('This email is already registered.')
        return value

    def create(self, validated_data):
        phone = validated_data.pop('phone', '')
        location = validated_data.pop('location', '')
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

    def get_role(self, obj):
        return 'admin' if obj.is_staff else 'user'

    def validate_email(self, value):
        if User.objects.filter(email__iexact=value).exclude(pk=self.instance.pk).exists():
            raise serializers.ValidationError('This email is already registered.')
        return value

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