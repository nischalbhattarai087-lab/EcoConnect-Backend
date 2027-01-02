from datetime import timedelta

from django import template
from django.contrib.auth import get_user_model
from django.db.models import Count, Q
from django.urls import reverse
from django.utils import timezone

from items.models import Item, ItemRequest
from reports.models import Report

register = template.Library()


@register.simple_tag
def dashboard():
    """The numbers at the top of the admin start page."""
    week_ago = timezone.now() - timedelta(days=7)
    users = get_user_model().objects.aggregate(
        total=Count('id'),
        new=Count('id', filter=Q(date_joined__gte=week_ago)),
        blocked=Count('id', filter=Q(is_active=False)),
    )
    items = Item.objects.aggregate(
        active=Count('id', filter=Q(status='available', is_hidden=False)),
        new=Count('id', filter=Q(created_at__gte=week_ago)),
        hidden=Count('id', filter=Q(is_hidden=True)),
    )
    deals = ItemRequest.objects.aggregate(
        pending=Count('id', filter=Q(status='pending')),
        accepted=Count('id', filter=Q(status='accepted')),
        completed=Count('id', filter=Q(status='completed')),
    )
    reports = Report.objects.aggregate(
        open=Count('id', filter=Q(status='open')),
        handled=Count('id', filter=~Q(status='open')),
    )
    user_list = reverse('admin:auth_user_changelist')
    item_list = reverse('admin:items_item_changelist')
    deal_list = reverse('admin:items_itemrequest_changelist')
    report_list = reverse('admin:reports_report_changelist')
    tiles = [
        ('Open reports', reports['open'], f"{reports['handled']} handled",
         f'{report_list}?status__exact=open'),
        ('Users', users['total'], f"{users['new']} new this week, {users['blocked']} blocked",
         user_list),
        ('Available listings', items['active'],
         f"{items['new']} new this week, {items['hidden']} hidden",
         f'{item_list}?status__exact=available&is_hidden__exact=0'),
        ('Deals in progress', deals['accepted'], f"{deals['pending']} waiting for an answer",
         f'{deal_list}?status__exact=accepted'),
        ('Finished deals', deals['completed'], 'since the start',
         f'{deal_list}?status__exact=completed'),
    ]
    counts = {
        (row['listing_type'], row['status']): row['total']
        for row in ItemRequest.objects.order_by().values('listing_type', 'status')
        .annotate(total=Count('id'))
    }
    listed = dict(
        Item.objects.filter(status='available', is_hidden=False).order_by()
        .values_list('listing_type').annotate(Count('id'))
    )
    types = [
        {'name': name, 'listed': listed.get(key, 0),
         'accepted': counts.get((key, 'accepted'), 0),
         'completed': counts.get((key, 'completed'), 0)}
        for key, name in Item.LISTING_TYPES
    ]
    return {'tiles': tiles, 'types': types}
