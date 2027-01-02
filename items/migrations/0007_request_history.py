from django.db import migrations, models
from django.db.models import F, OuterRef, Subquery


def fill_old_requests(apps, schema_editor):
    Item = apps.get_model('items', 'Item')
    ItemRequest = apps.get_model('items', 'ItemRequest')
    item = Item.objects.filter(pk=OuterRef('item_id'))
    ItemRequest.objects.update(listing_type=Subquery(item.values('listing_type')))
    # For other finished requests the real date is not known, so it stays empty.
    ItemRequest.objects.filter(status='completed').update(completed_at=F('returned_at'))


class Migration(migrations.Migration):

    dependencies = [
        ('items', '0006_exchange_offer'),
    ]

    operations = [
        migrations.AddField(
            model_name='itemrequest',
            name='completed_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='itemrequest',
            name='listing_type',
            field=models.CharField(
                choices=[('sell', 'Sell'), ('borrow', 'Borrow'),
                         ('exchange', 'Exchange'), ('donate', 'Donate')],
                default='', max_length=10,
            ),
            preserve_default=False,
        ),
        migrations.RunPython(fill_old_requests, migrations.RunPython.noop),
    ]
