"""The QR code that proves the two people met.

The requester shows a code and the owner scans it. That one scan finishes the
step of the deal that belongs to the type of the listing.
"""
import secrets
from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac
from rest_framework.exceptions import PermissionDenied

from .models import HandoverQR
from .request_rules import finish_handover, lock_request, refuse

CODE_LIFETIME = timedelta(minutes=5)
CODE_LENGTH = 8
# Without letters and numbers that look alike, because a code can be typed too.
CODE_LETTERS = 'ABCDEFGHJKMNPQRSTUVWXYZ23456789'


def _hash(request_id, code):
    return salted_hmac(
        'items.handover', f'{request_id}:{code}', algorithm='sha256'
    ).hexdigest()


def _check_ready(item_request):
    if item_request.handed_over_at:
        refuse('This item is already handed over.')
    if item_request.status != 'accepted':
        refuse('Only an accepted request can be handed over.')


@transaction.atomic
def create_handover_code(user, request_id):
    """A new code for the requester. Any earlier code stops working."""
    _, item_request = lock_request(request_id)
    if item_request.requester_id != user.id:
        raise PermissionDenied('Only the person who asked for the item has a QR code.')
    _check_ready(item_request)
    code = ''.join(secrets.choice(CODE_LETTERS) for _ in range(CODE_LENGTH))
    now = timezone.now()
    HandoverQR.objects.update_or_create(item_request=item_request, defaults={
        'code_hash': _hash(request_id, code), 'created_at': now,
        'expires_at': now + CODE_LIFETIME, 'used_at': None,
    })
    return code


@transaction.atomic
def confirm_handover(user, request_id, code):
    """The owner scanned the code, so the item changes hands now."""
    item, item_request = lock_request(request_id)
    if item.owner_id != user.id:
        raise PermissionDenied('Only the owner can confirm the handover.')
    _check_ready(item_request)
    qr = HandoverQR.objects.filter(item_request=item_request, used_at=None).first()
    if qr is None or not constant_time_compare(
        qr.code_hash, _hash(request_id, code.strip().upper())
    ):
        refuse('This is not the right code for this request.')
    if qr.expires_at <= timezone.now():
        refuse('This code has expired. Ask for a new one.')
    qr.used_at = timezone.now()
    qr.save(update_fields=['used_at'])
    finish_handover(item, item_request)
    return item_request
