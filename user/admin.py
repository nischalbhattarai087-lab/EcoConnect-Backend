from django.contrib import admin

from .models import PasswordResetOTP, Profile

admin.site.register(Profile)


@admin.register(PasswordResetOTP)
class PasswordResetOTPAdmin(admin.ModelAdmin):
    list_display = (
        'user',
        'created_at',
        'expires_at',
        'attempts',
        'is_used',
        'reset_token_expires_at',
    )
    list_filter = ('is_used',)
    search_fields = ('user__username', 'user__email')
    readonly_fields = (
        'otp_hash',
        'reset_token_hash',
        'created_at',
        'expires_at',
        'reset_token_expires_at',
    )
