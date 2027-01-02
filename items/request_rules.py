"""The rules for asking for an item and for answering such a request.

Every change locks the item rows first, also the item offered in an exchange.
Two people acting at the same moment are then handled one after the other, so
an item can never be promised twice.
"""
from datetime import timedelta

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from .models import Item, ItemRequest, today_in_nepal

ACCEPTED_MESSAGE = 'You accepted a request for this item. Reject that request first.'
EXCHANGE_MESSAGE = (
    'This item is part of an accepted exchange. '
    'Finish or cancel the exchange in Requests first.'
)
HISTORY_MESSAGE = (
    'This item is part of your history, so it cannot be deleted. '
    'Mark it as completed to hide it from other people.'
)
LENT_OUT_MESSAGE = 'This item is lent out. Mark it as returned first.'


def _refuse(message):
    raise ValidationError({'detail': message})


def requests_of(user):
    """Only the two people involved can see that a request exists."""
    return (
        ItemRequest.objects.filter(Q(requester=user) | Q(item__owner=user))
        .select_related(
            'requester', 'item__owner', 'item__category',
            'offered_item__owner', 'offered_item__category',
        )
        .prefetch_related('item__images', 'offered_item__images')
    )


def lock_item(item_id):
    """Must be called inside a transaction."""
    return Item.objects.select_for_update().filter(pk=item_id).first()


def _lock_items(*item_ids):
    # Always in the same order, so two exchanges cannot wait for each other.
    items = Item.objects.select_for_update().filter(pk__in=item_ids).order_by('pk')
    return {item.pk: item for item in items}


@transaction.atomic
def create_request(user, item_id, message, start_date=None, return_date=None,
                   offered_item_id=None):
    items = _lock_items(item_id, offered_item_id)
    item, offered_item = items.get(item_id), items.get(offered_item_id)
    if item is None:
        _refuse('This item no longer exists.')
    if item.owner_id == user.id:
        _refuse('You cannot request your own item.')
    if item.requests.filter(requester=user, status__in=ItemRequest.OPEN_STATUSES).exists():
        _refuse('You have already requested this item.')
    if item.status != 'available':
        _refuse('This item is not available any more.')
    _check_dates(item, start_date, return_date)
    _check_offer(user, item, offered_item)
    return ItemRequest.objects.create(
        item=item, requester=user, message=message, listing_type=item.listing_type,
        start_date=start_date, return_date=return_date, offered_item=offered_item,
    )


def _check_offer(user, item, offered_item):
    if item.listing_type != 'exchange':
        if offered_item:
            _refuse('Only items to exchange need an item in return.')
        return
    if offered_item is None:
        _refuse('Choose one of your items to offer.')
    if offered_item.owner_id != user.id:
        _refuse('You can only offer your own items.')
    if offered_item.status != 'available':
        _refuse('The item you offer is not available any more.')


def _check_dates(item, start_date, return_date):
    if item.listing_type != 'borrow':
        if start_date or return_date:
            _refuse('Only items to borrow have dates.')
        return
    if not start_date or not return_date:
        _refuse('Choose a start date and a return date.')
    today = today_in_nepal()
    if start_date < today:
        _refuse('The start date cannot be in the past.')
    if return_date < start_date:
        _refuse('The return date cannot be before the start date.')
    if return_date > today + timedelta(days=365):
        _refuse('Choose a return date within one year.')


@transaction.atomic
def accept_request(user, request_id):
    """Reserve the item for this person and turn down everyone else."""
    item, item_request = _lock_request(request_id)
    if item.owner_id != user.id:
        raise PermissionDenied('Only the owner of the item can accept a request.')
    if item_request.status != 'pending':
        _refuse('This request is not waiting for an answer any more.')
    if item.status == 'completed':
        _refuse('This item is already completed.')
    if item.requests.filter(status='accepted').exists():
        _refuse('You have already accepted another request for this item.')
    if item_request.return_date and item_request.return_date < today_in_nepal():
        _refuse('The dates of this request have already passed.')
    offered_item = item_request.offered_item
    if item.listing_type == 'exchange':
        if offered_item is None:
            _refuse('This request does not offer an item. Ask for a new request.')
        if offered_item.status != 'available':
            _refuse('The offered item is not available any more.')

    _save_status(item_request, 'accepted')
    items = _items_of(item, item_request)
    for each in items:
        _save_status(each, 'reserved')
    _close_pending(items)
    return item_request


@transaction.atomic
def reject_request(user, request_id):
    """The owner says no, also after accepting when the deal falls through."""
    item, item_request = _lock_request(request_id)
    if item.owner_id != user.id:
        raise PermissionDenied('Only the owner of the item can reject a request.')
    return _close_request(item, item_request, 'rejected')


@transaction.atomic
def cancel_request(user, request_id):
    """The person who asked changes their mind."""
    item, item_request = _lock_request(request_id)
    if item_request.requester_id != user.id:
        raise PermissionDenied('Only the person who sent a request can cancel it.')
    return _close_request(item, item_request, 'cancelled')


@transaction.atomic
def hand_over_item(user, request_id):
    """The owner gave the item to the borrower."""
    item, item_request = _lock_request(request_id)
    if item.owner_id != user.id:
        raise PermissionDenied('Only the owner can mark the item as handed over.')
    if item.listing_type != 'borrow':
        _refuse('Only items to borrow are handed over this way.')
    if item_request.status != 'accepted':
        _refuse('Accept the request before handing over the item.')
    if item_request.handed_over_at:
        _refuse('This item is already handed over.')
    item_request.handed_over_at = timezone.now()
    item_request.save(update_fields=['handed_over_at'])
    return item_request


@transaction.atomic
def return_item(user, request_id):
    """The owner got the item back, so other people can borrow it again."""
    item, item_request = _lock_request(request_id)
    if item.owner_id != user.id:
        raise PermissionDenied('Only the owner can mark the item as returned.')
    if not item_request.is_lent_out:
        _refuse('This item is not lent out.')
    item_request.returned_at = timezone.now()
    item_request.save(update_fields=['returned_at'])
    _complete(item_request)
    _save_status(item, 'available')
    return item_request


@transaction.atomic
def exchange_items(user, request_id):
    """The two people swapped their items, so both are finished."""
    item, item_request = _lock_request(request_id)
    if item.owner_id != user.id:
        raise PermissionDenied('Only the owner can mark the items as exchanged.')
    if item.listing_type != 'exchange':
        _refuse('This item is not for exchange.')
    if item_request.status != 'accepted':
        _refuse('Accept the request before exchanging the items.')
    _complete(item_request)
    items = _items_of(item, item_request)
    for each in items:
        _save_status(each, 'completed')
    _close_pending(items)
    return item_request


@transaction.atomic
def donate_item(user, request_id):
    """The owner gave the item away for free."""
    item, item_request = _lock_request(request_id)
    if item.owner_id != user.id:
        raise PermissionDenied('Only the owner can mark the item as donated.')
    if item.listing_type != 'donate':
        _refuse('This item is not a donation.')
    if item_request.status != 'accepted':
        _refuse('Accept the request before giving the item away.')
    _complete(item_request)
    _save_status(item, 'completed')
    _close_pending([item])
    return item_request


def check_listing_type_change(item, new_type):
    """People asked for the item under its current type."""
    if new_type != item.listing_type and item.requests.filter(
        status__in=ItemRequest.OPEN_STATUSES
    ).exists():
        _refuse('Answer the open requests before changing the listing type.')


def check_item_status_change(item, new_status):
    """Keep requests in step when the owner changes the item's own status."""
    if new_status == item.status:
        return
    _check_not_in_exchange(item)
    accepted = item.requests.filter(status='accepted').first()
    # A borrowed item comes back, so only its return completes the request.
    if accepted and (new_status == 'available' or item.listing_type == 'borrow'):
        _refuse(LENT_OUT_MESSAGE if accepted.is_lent_out else ACCEPTED_MESSAGE)
    if new_status == 'completed':
        if accepted:
            _complete(accepted)
        _close_pending([item])


def check_item_delete(item):
    _check_not_in_exchange(item)
    accepted = item.requests.filter(status='accepted').first()
    if accepted:
        _refuse(LENT_OUT_MESSAGE if accepted.is_lent_out else ACCEPTED_MESSAGE)
    # Deleting it would also remove the deal from the other person's history.
    if (item.requests.filter(status='completed').exists()
            or item.offers.filter(status='completed').exists()):
        _refuse(HISTORY_MESSAGE)
    _close_pending([item])


def _check_not_in_exchange(item):
    if item.offers.filter(status='accepted').exists() or (
        item.listing_type == 'exchange'
        and item.requests.filter(status='accepted').exists()
    ):
        _refuse(EXCHANGE_MESSAGE)


def _items_of(item, item_request):
    """The requested item, and the one offered for it in an exchange."""
    return [each for each in (item, item_request.offered_item) if each]


def _close_pending(items):
    """These items are taken, so nobody else can get them or be offered them."""
    pending = ItemRequest.objects.filter(status='pending')
    pending.filter(item__in=items).update(status='rejected')
    pending.filter(offered_item__in=items).update(status='cancelled')


def _lock_request(request_id):
    item_ids = ItemRequest.objects.filter(pk=request_id).values_list(
        'item_id', 'offered_item_id'
    ).first() or (None, None)
    items = _lock_items(*item_ids)
    item = items.get(item_ids[0])
    # Read the request only after the lock, so its status is up to date.
    item_request = ItemRequest.objects.filter(pk=request_id).first()
    if item is None or item_request is None:
        _refuse('This item no longer exists.')
    if item_request.offered_item_id:
        # The locked copy, so its status is up to date too.
        item_request.offered_item = items[item_request.offered_item_id]
    return item, item_request


def _close_request(item, item_request, new_status):
    if item_request.status not in ItemRequest.OPEN_STATUSES:
        _refuse('This request is already closed.')
    if item_request.is_lent_out:
        _refuse('This item is already handed over. It must be returned first.')
    if item_request.status == 'accepted':
        for each in _items_of(item, item_request):
            if each.status == 'reserved':
                _save_status(each, 'available')
    _save_status(item_request, new_status)
    return item_request


def _complete(item_request):
    item_request.status = 'completed'
    item_request.completed_at = timezone.now()
    item_request.save(update_fields=['status', 'completed_at'])


def _save_status(instance, status):
    instance.status = status
    instance.save(update_fields=['status'])
