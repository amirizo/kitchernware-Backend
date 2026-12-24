from django.shortcuts import get_object_or_404
from rest_framework import permissions, serializers, status
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.response import Response

from apps.core.permissions import IsAdminUser, IsPlatformAdmin

from apps.payments import senjaro

from .models import Plan, SubscriptionPayment, Vendor
from .subscription import cancel_latest_payment, next_period, record_payment, state


class PlanSerializer(serializers.ModelSerializer):
    class Meta:
        model = Plan
        fields = ['monthly_price', 'yearly_price', 'vat_percent', 'trial_days', 'grace_days']


class PaymentSerializer(serializers.ModelSerializer):
    recorded_by = serializers.SerializerMethodField()

    class Meta:
        model = SubscriptionPayment
        fields = ['id', 'period', 'amount', 'method', 'reference', 'starts_on', 'ends_on',
                  'recorded_by', 'created_at', 'cancelled_at']
        read_only_fields = ['starts_on', 'ends_on', 'created_at', 'cancelled_at']

    def get_recorded_by(self, payment):
        by = payment.recorded_by
        return (by.get_full_name() or by.email) if by else None


class SubscriptionChangeSerializer(serializers.Serializer):
    """Either free with no end date, or running until a date."""
    free = serializers.BooleanField(default=False)
    ends_on = serializers.DateField(required=False)

    def validate(self, data):
        if not data['free'] and 'ends_on' not in data:
            raise serializers.ValidationError({'ends_on': ['Pick an end date.']})
        return data


@api_view(['GET', 'PUT'])
@permission_classes([permissions.IsAuthenticated, IsPlatformAdmin])
def plan(request):
    """The one plan every shop is on: its prices, trial and extra days."""
    current = Plan.current()
    if request.method == 'PUT':
        serializer = PlanSerializer(current, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)
    return Response(PlanSerializer(current).data)


@api_view(['GET'])
@authentication_classes([])
@permission_classes([permissions.AllowAny])
def public_plan(request):
    """What the landing page tells people who don't have a shop yet."""
    data = PlanSerializer(Plan.current()).data
    return Response({key: data[key] for key in ('monthly_price', 'yearly_price', 'vat_percent', 'trial_days')})


@api_view(['GET'])
@permission_classes([IsAdminUser])
def own_subscription(request):
    """The signed-in administrator's shop: where it stands and what it costs."""
    vendor, current = request.user.vendor, Plan.current()
    latest = vendor.subscription_payments.filter(cancelled_at=None).first() if vendor.subscription == Vendor.PAID else None
    return Response({
        'subscription': state(vendor, current),
        'plan': PlanSerializer(current).data,
        # What they last paid for: monthly or yearly. None on a trial or when free
        'period': latest.period if latest else None,
        'can_pay': senjaro.available() and vendor.subscription != Vendor.FREE,
    })


def _detail(vendor):
    return {
        'subscription': state(vendor),
        # What a payment recorded today would cover
        'next': {
            period: dict(zip(('starts_on', 'ends_on'), next_period(vendor, period)))
            for period, _ in SubscriptionPayment.PERIODS
        },
        'payments': PaymentSerializer(vendor.subscription_payments.select_related('recorded_by'), many=True).data,
    }


@api_view(['GET', 'PUT'])
@permission_classes([permissions.IsAuthenticated, IsPlatformAdmin])
def shop_subscription(request, vendor_id):
    """Platform admins: a shop's subscription. PUT sets its end date by hand, or makes it free."""
    vendor = get_object_or_404(Vendor, pk=vendor_id)
    if request.method == 'PUT':
        serializer = SubscriptionChangeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if serializer.validated_data['free']:
            vendor.subscription, vendor.subscription_ends_on = Vendor.FREE, None
        else:
            has_paid = vendor.subscription_payments.filter(cancelled_at=None).exists()
            vendor.subscription = Vendor.PAID if has_paid else Vendor.TRIAL
            vendor.subscription_ends_on = serializer.validated_data['ends_on']
        vendor.save(update_fields=['subscription', 'subscription_ends_on', 'updated_at'])
    return Response(_detail(vendor))


@api_view(['POST'])
@permission_classes([permissions.IsAuthenticated, IsPlatformAdmin])
def shop_payments(request, vendor_id):
    """Record money received from a shop, which renews it for a month or a year."""
    vendor = get_object_or_404(Vendor, pk=vendor_id)
    serializer = PaymentSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    record_payment(vendor, request.user, **serializer.validated_data)
    vendor.refresh_from_db()
    return Response(_detail(vendor), status=status.HTTP_201_CREATED)


@api_view(['POST'])
@permission_classes([permissions.IsAuthenticated, IsPlatformAdmin])
def cancel_payment(request, vendor_id, payment_id):
    vendor = get_object_or_404(Vendor, pk=vendor_id)
    if cancel_latest_payment(vendor, payment_id) is None:
        return Response({'detail': 'Only the latest payment can be undone.'}, status=status.HTTP_400_BAD_REQUEST)
    vendor.refresh_from_db()
    return Response(_detail(vendor))
