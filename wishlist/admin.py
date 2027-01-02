from django.contrib import admin

from .models import Wish


@admin.register(Wish)
class WishAdmin(admin.ModelAdmin):
    """Read only: shows an admin what people are looking for."""

    list_display = ('__str__', 'user', 'category', 'listing_type', 'max_price', 'created_at')
    list_filter = ('listing_type', 'category')
    list_select_related = ('user', 'category')
    search_fields = ('search', 'user__email')

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
