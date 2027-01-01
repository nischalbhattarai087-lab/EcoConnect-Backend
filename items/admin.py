from django.contrib import admin

from .models import Category, Item, ItemImage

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
