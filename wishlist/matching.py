"""Finds the items that fit what a person is looking for."""
from django.db.models import Count, Q

from items.filters import contains_words
from items.models import Item


def items_to_match(user):
    """Everything other people offer at the moment."""
    return Item.objects.filter(
        status='available', is_hidden=False, owner__is_active=True,
    ).exclude(owner=user)


def fits(wish) -> Q:
    """The rule for one wish. The words work the same as in the search."""
    rule = contains_words(wish.search)
    if wish.category_id:
        rule &= Q(category=wish.category_id)
    if wish.listing_type:
        rule &= Q(listing_type=wish.listing_type)
    if wish.max_price is not None:
        # An item without a price costs nothing, so it is never too expensive.
        rule &= Q(price__lte=wish.max_price) | Q(price=None)
    return rule


def is_new(wish) -> Q:
    return fits(wish) & Q(id__gt=wish.last_seen_item)


def add_counts(user, wishes):
    """Set match_count and new_count on every wish, with a single query."""
    counts = {}
    for wish in wishes:
        counts[f'match_{wish.pk}'] = Count('pk', filter=fits(wish))
        counts[f'new_{wish.pk}'] = Count('pk', filter=is_new(wish))
    numbers = items_to_match(user).aggregate(**counts) if counts else {}
    for wish in wishes:
        wish.match_count = numbers[f'match_{wish.pk}']
        wish.new_count = numbers[f'new_{wish.pk}']
    return wishes


def count_new_items(user) -> int:
    """An item that fits two wishes counts once."""
    wishes = list(user.wishes.all())
    if not wishes:
        return 0
    rule = Q()
    for wish in wishes:
        rule |= is_new(wish)
    return items_to_match(user).filter(rule).count()
