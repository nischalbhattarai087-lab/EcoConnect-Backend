from django.contrib import admin

from .models import Review


@admin.register(Review)
class ReviewAdmin(admin.ModelAdmin):
    """An admin can remove a bad review, but not write or change one."""

    list_display = ('reviewed_user', 'rating', 'comment', 'reviewer', 'created_at')
    list_filter = ('rating',)
    search_fields = ('comment', 'reviewer__email', 'reviewed_user__email')

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
