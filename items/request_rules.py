"""The rules for asking for an item and for answering such a request.

Every change locks the item row first. Two people acting at the same moment are
then handled one after the other, so an item can never be promised twice.
"""
from django.db import transaction
from rest_framework.exceptions import PermissionDenied, ValidationError

from .models import Item, ItemRequest


def _refuse(message):
    raise ValidationError({'detail': message})


def lock_item(item_id):
    """Must be called inside a transaction."""
    return Item.objects.select_for_update().filter(pk=item_id).first()


@transaction.atomic
def create_request(user, item_id, message):
    item = lock_item(item_id)
    if item is None:
        _refuse('This item no longer exists.')
    if item.owner_id == user.id:
        _refuse('You cannot request your own item.')
    if item.requests.filter(requester=user, status__in=ItemRequest.OPEN_STATUSES).exists():
        _refuse('You have already requested this item.')
    if item.status != 'available':
        _refuse('This item is not available any more.')
    return ItemRequest.objects.create(item=item, requester=user, message=message)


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

    _save_status(item_request, 'accepted')
    _save_status(item, 'reserved')
    item.requests.filter(status='pending').update(status='rejected')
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


def check_item_status_change(item, new_status):
    """Keep requests in step when the owner changes the item's own status."""
    if new_status == item.status:
        return
    accepted = item.requests.filter(status='accepted')
    if new_status == 'completed':
        accepted.update(status='completed')
        item.requests.filter(status='pending').update(status='rejected')
    elif new_status == 'available' and accepted.exists():
        _refuse('You accepted a request for this item. Reject that request first.')


def check_item_delete(item):
    if item.requests.filter(status='accepted').exists():
        _refuse('You accepted a request for this item. Reject that request first.')


def _lock_request(request_id):
    item_id = ItemRequest.objects.filter(pk=request_id).values_list('item_id', flat=True).first()
    item = lock_item(item_id)
    # Read the request only after the lock, so its status is up to date.
    item_request = ItemRequest.objects.filter(pk=request_id).first()
    if item is None or item_request is None:
        _refuse('This item no longer exists.')
    return item, item_request


def _close_request(item, item_request, new_status):
    if item_request.status not in ItemRequest.OPEN_STATUSES:
        _refuse('This request is already closed.')
    if item_request.status == 'accepted' and item.status == 'reserved':
        _save_status(item, 'available')
    _save_status(item_request, new_status)
    return item_request


def _save_status(instance, status):
    instance.status = status
    instance.save(update_fields=['status'])
