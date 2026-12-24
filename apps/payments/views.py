import re
from datetime import timedelta

from django.conf import settings
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import permissions, serializers, status
from rest_framework.decorators import api_view, authentication_classes, permission_classes, throttle_classes
from rest_framework.exceptions import APIException, ValidationError
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle

from apps.core.permissions import IsAdminUser, IsPlatformAdmin
from apps.core.pagination import StandardResultsSetPagination
from apps.core.utils import tanzanian_mobile
from apps.vendors.models import Plan, Vendor
from apps.whatsapp import credits, kliqo

from . import records, senjaro
from .models import OnlinePayment
from .service import NO_ANSWER, UNCONFIRMED, is_undecided, refresh, start, undecided

# A second press on "Pay" within this time is the same payment
SAME_WITHIN = timedelta(minutes=2)


class NotAvailable(APIException):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    default_detail = "Online payment isn't available right now."


CARD_DETAILS = ('email', 'country', 'city', 'address')


class PayThrottle(UserRateThrottle):
    # Each one makes somebody's phone ask for a PIN
    scope = 'pay'

    def allow_request(self, request, view):
        return request.method != 'POST' or super().allow_request(request, view)


class StartSerializer(serializers.Serializer):
    item = serializers.ChoiceField(OnlinePayment.ITEMS)
    pack = serializers.CharField(max_length=50, required=False)
    method = serializers.ChoiceField(OnlinePayment.METHODS)
    phone = serializers.CharField(max_length=30)
    # Cards only: the card company asks for them
    email = serializers.EmailField(required=False)
    country = serializers.CharField(max_length=60, required=False)
    city = serializers.CharField(max_length=60, required=False)
    address = serializers.CharField(max_length=120, required=False)

    def validate(self, data):
        if data['method'] == OnlinePayment.MOBILE:
            data['phone'] = tanzanian_mobile(data['phone'])
            if not data['phone']:
                raise serializers.ValidationError({'phone': ['Enter a Tanzanian mobile number, such as 0712 345 678.']})
            return data
        digits = re.sub(r'\D', '', data['phone'])
        data['phone'] = tanzanian_mobile(data['phone']) or digits
        if data['phone'].startswith('0') or not 9 <= len(digits) <= 15:
            raise serializers.ValidationError({'phone': ['Enter a phone number with its country code.']})
        missing = {f: ['Fill this in.'] for f in CARD_DETAILS if not data.get(f)}
        if missing:
            raise serializers.ValidationError(missing)
        return data


class OnlinePaymentSerializer(serializers.ModelSerializer):
    problem = serializers.SerializerMethodField()

    class Meta:
        model = OnlinePayment
        fields = ['id', 'item', 'title', 'amount', 'credits', 'method', 'phone', 'status', 'checkout_url', 'problem']

    def get_problem(self, payment):
        return UNCONFIRMED if payment.error == NO_ANSWER else ''


def _offer(vendor, item, pack):
    """
    What it is and what it costs, from our own prices: never from the browser. A pack can also be
    added to a subscription, and is then paid with it.
    """
    extra = {}
    if item == OnlinePayment.WHATSAPP or pack:
        if not kliqo.available():
            raise ValidationError({'detail': "WhatsApp reports can't be bought yet."})
        found = next((p for p in credits.prices()['packs'] if p['code'] == pack), None)
        if not found:
            raise ValidationError({'detail': 'This pack is no longer sold. Reload the page.'})
        price = round(float(found['price']))
        extra = {'title': f"WhatsApp {found['name']}", 'amount': price, 'credits': found['credits'], 'credits_price': price}
    if item == OnlinePayment.WHATSAPP:
        return extra
    if vendor.subscription == Vendor.FREE:
        raise ValidationError({'detail': 'Your shop is free. There is nothing to pay.'})
    plan = Plan.current()
    price = plan.monthly_price if item == OnlinePayment.MONTHLY else plan.yearly_price
    if not price:
        raise ValidationError({'detail': 'This is no longer sold. Reload the page.'})
    title = f"Subscription, {dict(OnlinePayment.ITEMS)[item].lower()}"
    if extra:
        return {**extra, 'title': f"{title}, and {extra['title']}", 'amount': round(price) + extra['amount']}
    return {'title': title, 'amount': round(price)}


def _request(payment, user, data):
    """The body Senjaro wants."""
    customer = {'firstname': user.first_name or payment.vendor.name, 'lastname': user.last_name or 'Customer'}
    body = {
        'payment_type': payment.method,
        'details': {'amount': payment.amount, 'currency': 'TZS'},
        'customer': customer,
        'submerchant_id': '',
        'webhook_url': f'{settings.SENJARO_WEBHOOK_SITE.rstrip("/")}/api/payments/{payment.id}/hook/',
    }
    if payment.method == OnlinePayment.CARD:
        customer.update(phone_number=payment.phone, **{f: data[f] for f in CARD_DETAILS})
    else:
        body['phone_number'] = payment.phone
    return body


@api_view(['POST'])
@permission_classes([IsAdminUser])
@throttle_classes([PayThrottle])
def begin(request):
    """Start paying for the subscription or a WhatsApp pack."""
    if not senjaro.available():
        raise NotAvailable()
    serializer = StartSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data, vendor = serializer.validated_data, request.user.vendor
    payment = OnlinePayment(
        vendor=vendor, started_by=request.user, item=data['item'], method=data['method'], phone=data['phone'],
        details={f: data[f] for f in CARD_DETAILS} if data['method'] == OnlinePayment.CARD else {},
        **_offer(vendor, data['item'], data.get('pack')),
    )
    payment.vat_percent = Plan.current().vat_percent
    payment.vat = round(payment.amount * payment.vat_percent / (100 + payment.vat_percent))
    same = vendor.online_payments.filter(
        status=OnlinePayment.PENDING, item=payment.item, method=payment.method, phone=payment.phone, title=payment.title,
        amount=payment.amount, created_at__gt=timezone.now() - SAME_WITHIN,
    ).first()
    if same:
        return Response(OnlinePaymentSerializer(same).data)
    payment.request = _request(payment, request.user, data)
    payment.save()
    try:
        start(payment)
    except senjaro.Refused as exc:
        if str(exc)[:3] in ('401', '403', '429'):
            raise NotAvailable()
        raise ValidationError({'detail': 'The payment could not be started. Check the phone number and try again.'})
    return Response(OnlinePaymentSerializer(payment).data, status=status.HTTP_201_CREATED)


@api_view(['GET'])
@permission_classes([IsAdminUser])
def saved_details(request):
    """
    What we know of the person paying, so they needn't type it: what they paid with last time, then
    their profile, then their shop. What we don't know is empty.
    """
    user, vendor = request.user, request.user.vendor
    mine = vendor.online_payments.filter(started_by=user)
    last = mine.filter(status=OnlinePayment.PAID).first()
    card = mine.filter(method=OnlinePayment.CARD).exclude(reference='').first()
    known = card.details if card else {}
    phones = (last.phone if last else '', user.phone, vendor.phone)
    return Response({
        'phone': next(filter(None, map(tanzanian_mobile, phones)), ''),
        'email': known.get('email') or user.email,
        'address': known.get('address') or ', '.join((user.address or vendor.address).split('\n')).replace('\r', '')[:120],
        'city': known.get('city', ''),
        'country': known.get('country') or 'Tanzania',
        'vat_percent': Plan.current().vat_percent,
    })


@api_view(['GET'])
@permission_classes([IsAdminUser])
def detail(request, pk):
    """How a payment is going. The page asks every few seconds while somebody pays."""
    payment = get_object_or_404(request.user.vendor.online_payments, pk=pk)
    if is_undecided(payment):
        payment = refresh(payment)
    return Response(OnlinePaymentSerializer(payment).data)


@api_view(['GET'])
@permission_classes([IsAdminUser])
def record_list(request):
    """Everything this shop paid us, and what it recently tried to pay."""
    return Response(records.all_records(request.user.vendor))


@api_view(['GET'])
@permission_classes([IsAdminUser])
def record(request, key):
    return Response(records.one_record(request.user.vendor, key))


@api_view(['GET'])
@permission_classes([IsPlatformAdmin])
def platform_list(request):
    """Platform admins: what every shop paid us or tried to. ?status=paid|pending|unpaid, ?search="""
    paginator = StandardResultsSetPagination()
    params = request.query_params
    page = paginator.paginate_queryset(
        records.platform_index(params.get('status', ''), params.get('search', '').strip()), request)
    return paginator.get_paginated_response(records.platform_rows(page))


@api_view(['GET'])
@permission_classes([IsPlatformAdmin])
def platform_trend(request):
    """Platform admins: payments over time by how they ended. ?range=30d|90d|12m"""
    return Response(records.platform_trend(request.query_params.get('range', '30d')))


@api_view(['GET'])
@permission_classes([IsPlatformAdmin])
def platform_record(request, key):
    return Response(records.platform_record(key))


@api_view(['GET'])
@permission_classes([IsAdminUser])
def settle(request):
    """
    Look again at what this shop was paying when it last left, such as on the card page. Asked when
    the subscription or WhatsApp page opens; says how many turned out to be paid.
    """
    recent = timezone.now() - timedelta(hours=2)
    waiting = request.user.vendor.online_payments.filter(undecided(), created_at__gt=recent).exclude(reference='')[:3]
    return Response({'paid': sum(refresh(p).status == OnlinePayment.PAID for p in waiting)})


@api_view(['GET'])
@permission_classes([IsAdminUser])
def latest_card(request):
    """For the page people land on after paying by card."""
    payment = request.user.vendor.online_payments.filter(method=OnlinePayment.CARD).first()
    if payment and is_undecided(payment):
        payment = refresh(payment)
    return Response(payment and OnlinePaymentSerializer(payment).data)


@api_view(['POST'])
@authentication_classes([])
@permission_classes([permissions.AllowAny])
def hook(request, pk):
    """
    Senjaro says something happened. Its notifications aren't signed, so what they say is ignored:
    we go and ask Senjaro ourselves. The address has the payment's id in it, which only we and they know.
    """
    refresh(get_object_or_404(OnlinePayment, pk=pk), now=True)
    return Response({'received': True})
