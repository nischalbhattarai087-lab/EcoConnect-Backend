from django.contrib import admin

from .models import Category, Item, ItemImage, ItemRequest

admin.site.register(Category)


class ItemImageInline(admin.TabularInline):
    model = ItemImage
    extra = 0


@admin.register(Item)
class ItemAdmin(admin.ModelAdmin):
    list_display = ('title', 'owner', 'category', 'listing_type', 'price', 'status', 'created_at')
    list_filter = ('listing_type', 'status', 'condition', 'category')
    search_fields = ('title', 'description', 'owner__email')
    inlines = [ItemImageInline]


@admin.register(ItemRequest)
class ItemRequestAdmin(admin.ModelAdmin):
    """Read only: the app keeps the item's status in step, the admin would not."""

    list_display = (
        'item', 'listing_type', 'requester', 'offered_item', 'status', 'start_date', 'return_date',
        'handed_over_at', 'returned_at', 'completed_at', 'created_at',
    )
    list_filter = ('status', 'listing_type')
    search_fields = ('item__title', 'requester__email')

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
