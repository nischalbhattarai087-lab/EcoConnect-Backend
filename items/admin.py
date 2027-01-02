from django.contrib import admin
from django.urls import reverse
from django.utils.html import format_html

from .models import Category, Item, ItemImage, ItemRequest
from .request_rules import hide_item

admin.site.register(Category)


class ItemImageInline(admin.TabularInline):
    """An admin can remove a bad photo. Photos are added in the app."""

    model = ItemImage
    extra = 0
    fields = ('preview',)
    readonly_fields = fields

    def has_add_permission(self, request, obj=None):
        return False

    @admin.display(description='photo')
    def preview(self, photo):
        return format_html(
            '<a href="{0}"><img src="{0}" alt="" style="max-height: 120px"></a>', photo.image.url
        )


@admin.register(Item)
class ItemAdmin(admin.ModelAdmin):
    """An admin hides a bad listing. It is never deleted, because deals need it."""

    list_display = (
        'title', 'owner_link', 'category', 'listing_type', 'price', 'status', 'is_hidden',
        'created_at',
    )
    list_filter = ('is_hidden', 'listing_type', 'status', 'condition', 'category')
    list_select_related = ('owner', 'category')
    search_fields = ('title', 'description', 'owner__email')
    # The app keeps the type and the status in step with the requests.
    fields = (
        'title', 'description', 'category', 'condition', 'location', 'price',
        'owner_link', 'listing_type', 'status', 'is_hidden', 'created_at',
    )
    readonly_fields = (
        'price', 'owner_link', 'listing_type', 'status', 'is_hidden', 'created_at',
    )
    inlines = [ItemImageInline]
    actions = ('hide', 'show')

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def save_model(self, request, obj, form, change):
        # Only what was edited, so a deal made at this moment is not undone.
        if form.changed_data:
            obj.save(update_fields=form.changed_data)

    @admin.display(description='owner', ordering='owner__email')
    def owner_link(self, item):
        return format_html(
            '<a href="{}">{}</a>',
            reverse('admin:auth_user_change', args=[item.owner_id]),
            item.owner.email or item.owner.username,
        )

    @admin.action(description='Hide the selected listings', permissions=['change'])
    def hide(self, request, queryset):
        items = list(queryset.filter(is_hidden=False))
        for item in items:
            hide_item(item.pk)
            self.log_change(request, item, 'Hidden.')
        self.message_user(request, f'{len(items)} hidden.')

    @admin.action(description='Show the selected listings again', permissions=['change'])
    def show(self, request, queryset):
        items = list(queryset.filter(is_hidden=True))
        for item in items:
            item.is_hidden = False
            item.save(update_fields=['is_hidden'])
            self.log_change(request, item, 'Shown again.')
        self.message_user(request, f'{len(items)} shown again.')


@admin.register(ItemRequest)
class ItemRequestAdmin(admin.ModelAdmin):
    """Read only: the app keeps the item's status in step, the admin would not."""

    list_display = (
        'item', 'listing_type', 'requester', 'offered_item', 'status', 'start_date', 'return_date',
        'scanned_at', 'returned_at', 'completed_at', 'created_at',
    )
    list_filter = ('status', 'listing_type')
    list_select_related = ('item', 'requester', 'offered_item', 'handover_qr')
    search_fields = ('item__title', 'requester__email')

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.display(description='QR code scanned at')
    def scanned_at(self, item_request):
        qr = getattr(item_request, 'handover_qr', None)
        return qr.used_at if qr else None
