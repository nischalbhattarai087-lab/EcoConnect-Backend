from django.db import migrations

CATEGORIES = [
    'Books', 'Clothes', 'Electronics', 'Furniture', 'Kitchen',
    'Sports', 'Tools', 'Toys', 'Other',
]


def add_categories(apps, schema_editor):
    Category = apps.get_model('items', 'Category')
    for name in CATEGORIES:
        Category.objects.get_or_create(name=name)


class Migration(migrations.Migration):

    dependencies = [
        ('items', '0002_item_listing_fields'),
    ]

    operations = [
        migrations.RunPython(add_categories, migrations.RunPython.noop),
    ]
