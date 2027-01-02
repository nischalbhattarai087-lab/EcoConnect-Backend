from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.admin import UserAdmin

from .models import PasswordResetOTP, Profile

User = get_user_model()


def block_user(user):
    """Blocked people cannot log in and their listings leave the feed.

    Returns False for a superuser, who cannot be blocked.
    """
    if user.is_superuser:
        return False
    user.is_active = False
    user.save(update_fields=['is_active'])
    return True


class ProfileInline(admin.StackedInline):
    model = Profile
    can_delete = False


admin.site.unregister(User)


@admin.register(User)
class EcoUserAdmin(UserAdmin):
    """People sign up in the app. Here an admin finds and blocks them."""

    list_display = ('email', 'first_name', 'phone', 'is_active', 'is_staff', 'date_joined')
    list_filter = ('is_active', 'is_staff', 'date_joined')
    list_select_related = ('profile',)
    search_fields = ('email', 'first_name', 'profile__phone')
    ordering = ('-date_joined',)
    inlines = [ProfileInline]
    actions = ('block', 'unblock')
    fieldsets = (
        (None, {'fields': ('username', 'email', 'password')}),
        ('Person', {'fields': ('first_name',)}),
        ('Access', {
            'fields': ('is_active', 'is_staff', 'is_superuser', 'groups', 'user_permissions'),
            'description': 'Block or unblock people with the actions in the user list.',
        }),
        ('Dates', {'fields': ('last_login', 'date_joined')}),
    )

    @admin.display(description='phone')
    def phone(self, user):
        profile = getattr(user, 'profile', None)
        return profile.phone if profile else ''

    def get_readonly_fields(self, request, obj=None):
        # People log in with their email, so it is not changed from here.
        fixed = ('username', 'email', 'is_active', 'last_login', 'date_joined')
        if request.user.is_superuser:
            return fixed
        # Otherwise a helper could turn itself into a superuser.
        return fixed + ('is_staff', 'is_superuser', 'groups', 'user_permissions')

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        if obj is not None and obj.is_superuser and not request.user.is_superuser:
            return False
        return super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        # It would also delete the other people's history with this person.
        return False

    @admin.action(description='Block the selected people', permissions=['change'])
    def block(self, request, queryset):
        blocked = [user for user in queryset.exclude(pk=request.user.pk) if block_user(user)]
        for user in blocked:
            self.log_change(request, user, 'Blocked.')
        self.message_user(
            request, f'{len(blocked)} blocked. Superusers and yourself are left out.'
        )

    @admin.action(description='Unblock the selected people', permissions=['change'])
    def unblock(self, request, queryset):
        users = list(queryset.filter(is_active=False))
        for user in users:
            user.is_active = True
            user.save(update_fields=['is_active'])
            self.log_change(request, user, 'Unblocked.')
        self.message_user(request, f'{len(users)} unblocked.')


@admin.register(PasswordResetOTP)
class PasswordResetOTPAdmin(admin.ModelAdmin):
    """Read only, and without the hashes of the codes."""

    list_display = (
        'user', 'created_at', 'expires_at', 'attempts', 'is_used', 'reset_token_expires_at',
    )
    list_filter = ('is_used',)
    search_fields = ('user__username', 'user__email')
    exclude = ('otp_hash', 'reset_token_hash')

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
