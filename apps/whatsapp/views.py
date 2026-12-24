import re

from django.db import transaction
from django.db.models import Sum
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle

from apps.core.permissions import IsAdminUser, IsPlatformAdmin
from apps.core.utils import tanzanian_mobile
from apps.payments import senjaro
from apps.vendors.models import Vendor

from . import credits, kliqo
from .models import Credit, Message, Recipient
from .reports import NO_CREDITS, send_test

MAX_RECIPIENTS = 3
TESTS_A_DAY = 3


class NotSent(APIException):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    default_detail = "WhatsApp couldn't be reached. Try again in a few minutes."


class CodeThrottle(UserRateThrottle):
    # Every code costs money and lands on somebody's phone
    scope = 'whatsapp_code'


class RecipientSerializer(serializers.ModelSerializer):
    last_message = serializers.SerializerMethodField()

    class Meta:
        model = Recipient
        fields = ['id', 'name', 'phone', 'language', 'sales', 'best_sellers', 'low_stock', 'send_at', 'last_message']

    def get_fields(self):
        fields = super().get_fields()
        if self.instance is not None:
            fields['phone'].read_only = True  # it was confirmed; another phone is another recipient
        return fields

    def get_last_message(self, recipient):
        last = recipient.messages.first()
        return last and {'status': last.status, 'no_credits': last.error == NO_CREDITS, 'at': last.created_at}

    def validate_phone(self, value):
        digits = tanzanian_mobile(value)
        if not digits:
            raise serializers.ValidationError('Enter a Tanzanian mobile number, such as 0712 345 678.')
        return digits


class CreditSerializer(serializers.ModelSerializer):
    added_by = serializers.SerializerMethodField()

    class Meta:
        model = Credit
        fields = ['id', 'credits', 'note', 'added_by', 'created_at']

    def get_added_by(self, entry):
        by = entry.added_by
        return (by.get_full_name() or by.email) if by else None

    def validate_credits(self, value):
        if not value or abs(value) > 100_000:
            raise serializers.ValidationError('Enter up to 100,000 credits.')
        return value


@api_view(['GET'])
@permission_classes([IsAdminUser])
def overview(request):
    vendor = request.user.vendor
    return Response({
        'available': kliqo.available(),
        'can_pay': kliqo.available() and senjaro.available(),
        'credits': vendor.whatsapp_credits,
        **credits.prices(),
        'most_recipients': MAX_RECIPIENTS,
        'recipients': RecipientSerializer(vendor.whatsapp_recipients.exclude(verified_at=None), many=True).data,
    })


@api_view(['POST'])
@permission_classes([IsAdminUser])
@throttle_classes([CodeThrottle])
def add_recipient(request):
    """Send a code to the phone. It gets reports once the code is confirmed. Asking again sends a new code."""
    vendor = request.user.vendor
    if vendor.whatsapp_credits < credits.prices()['cost']:
        raise PermissionDenied('Your shop has no WhatsApp credits left.')
    serializer = RecipientSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    with transaction.atomic():
        Vendor.objects.select_for_update().get(pk=vendor.pk)
        confirmed = vendor.whatsapp_recipients.exclude(verified_at=None)
        if confirmed.filter(phone=data['phone']).exists():
            raise ValidationError({'phone': ['This number already gets reports.']})
        if confirmed.count() >= MAX_RECIPIENTS:
            raise ValidationError({'detail': f'You can add up to {MAX_RECIPIENTS} numbers.'})
        # Numbers nobody confirmed are not kept
        vendor.whatsapp_recipients.filter(verified_at=None).exclude(phone=data['phone']).delete()
        recipient, _ = Recipient.objects.update_or_create(vendor=vendor, phone=data['phone'], defaults=data)
    try:
        recipient.verification_id = kliqo.send_code(recipient.phone, recipient.language)
    except kliqo.KliqoError as exc:
        if exc.code == 'INVALID_NUMBER':
            raise ValidationError({'phone': ["That number can't get a WhatsApp code. Check it."]})
        if exc.code == 'RESEND_COOLDOWN' or 'LIMIT' in exc.code:
            raise ValidationError({'detail': 'Too many codes were sent to this number. Try again later.'})
        kliqo.logger.error('WhatsApp code not sent: %s', exc.code)
        raise NotSent()
    recipient.save(update_fields=['verification_id'])
    return Response(RecipientSerializer(recipient).data, status=status.HTTP_201_CREATED)


@api_view(['POST'])
@permission_classes([IsAdminUser])
def confirm_recipient(request, pk):
    vendor = request.user.vendor
    recipient = get_object_or_404(vendor.whatsapp_recipients, pk=pk, verified_at=None)
    code = re.sub(r'\s', '', str(request.data.get('code') or ''))
    try:
        right = bool(recipient.verification_id) and kliqo.check_code(recipient.verification_id, code)
    except kliqo.KliqoError:
        raise NotSent()
    if not right:
        raise ValidationError({'detail': 'That code is wrong or has expired. Check WhatsApp, or ask for a new one.'})
    with transaction.atomic():
        Vendor.objects.select_for_update().get(pk=vendor.pk)
        if vendor.whatsapp_recipients.exclude(verified_at=None).count() >= MAX_RECIPIENTS:
            raise ValidationError({'detail': f'You can add up to {MAX_RECIPIENTS} numbers.'})
        recipient.verified_at, recipient.verification_id = timezone.now(), ''
        recipient.save(update_fields=['verified_at', 'verification_id'])
    return Response(RecipientSerializer(recipient).data)


@api_view(['PUT', 'DELETE'])
@permission_classes([IsAdminUser])
def recipient_detail(request, pk):
    recipient = get_object_or_404(request.user.vendor.whatsapp_recipients, pk=pk)
    if request.method == 'DELETE':
        recipient.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
    serializer = RecipientSerializer(recipient, data=request.data, partial=True)
    serializer.is_valid(raise_exception=True)
    serializer.save()
    return Response(serializer.data)


@api_view(['POST'])
@permission_classes([IsAdminUser])
def test_recipient(request, pk):
    """Send today's sales so far, to see that it arrives."""
    recipient = get_object_or_404(request.user.vendor.whatsapp_recipients.exclude(verified_at=None), pk=pk)
    if recipient.messages.filter(report=Message.TEST, day=timezone.localdate()).count() >= TESTS_A_DAY:
        raise ValidationError({'detail': f'You can send {TESTS_A_DAY} tests a day to each number.'})
    message = send_test(recipient)
    if message.error == NO_CREDITS:
        message.delete()
        raise PermissionDenied('Your shop has no WhatsApp credits left.')
    if message.status == Message.FAILED:
        kliqo.logger.error('WhatsApp test not sent: %s', message.error)
        raise NotSent()
    return Response(RecipientSerializer(recipient).data)


@api_view(['GET', 'POST'])
@permission_classes([IsPlatformAdmin])
def shop(request, vendor_id):
    """Platform admins: a shop's WhatsApp credits. POST adds some, or takes some back."""
    vendor = get_object_or_404(Vendor, pk=vendor_id)
    if request.method == 'POST':
        serializer = CreditSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if not credits.add(vendor, by=request.user, **serializer.validated_data):
            raise ValidationError({'credits': ['The shop has fewer credits than that.']})
        vendor.refresh_from_db()
    return Response({
        'credits': vendor.whatsapp_credits,
        'cost': credits.prices()['cost'],
        'recipients': vendor.whatsapp_recipients.exclude(verified_at=None).count(),
        'entries': CreditSerializer(vendor.whatsapp_credit_entries.select_related('added_by')[:20], many=True).data,
    })


@api_view(['GET'])
@permission_classes([IsPlatformAdmin])
def platform(request):
    """This app is one customer of Kliqo: what its account holds, and what of that shops already own."""
    balance = None
    if kliqo.connected():
        try:
            balance = kliqo.call('GET', '/wallet')['whatsapp']['credits']
        except (kliqo.KliqoError, KeyError, TypeError):
            kliqo.logger.exception('The Kliqo balance could not be read')
    return Response({
        'connected': kliqo.connected(),
        'balance': balance,
        'owned_by_shops': Vendor.objects.aggregate(n=Sum('whatsapp_credits'))['n'] or 0,
        **credits.prices(),
    })
