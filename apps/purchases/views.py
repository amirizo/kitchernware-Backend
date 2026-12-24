from decimal import Decimal

from django.db.models import Count, DecimalField, F, Max, OuterRef, Q, Subquery, Sum, Value
from django.db.models.functions import Coalesce
from django.http import HttpResponse
from django.utils.dateparse import parse_date
from rest_framework import filters, mixins, permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.core.permissions import IsAdminUser
from apps.core.tenancy import VendorScopedMixin, current_vendor
from apps.vendors.money import ShopMoney

from .models import Purchase, Supplier, SupplierPayment
from .serializers import (
    NewPurchaseSerializer, PurchaseDetailSerializer, PurchaseSerializer, SupplierPaymentSerializer,
    SupplierSerializer,
)
from . import importer
from .services import receive

MONEY = DecimalField(max_digits=14, decimal_places=2)
ZERO = Value(Decimal('0'), output_field=MONEY)


def _date(request, name):
    try:
        return parse_date(request.query_params.get(name) or '')
    except ValueError:
        return None


def paid_subquery():
    """Total paid against each purchase (a subquery, so it doesn't multiply with item joins)."""
    return Coalesce(
        Subquery(
            SupplierPayment.objects.filter(purchase=OuterRef('pk'))
            .values('purchase').annotate(t=Sum('amount')).values('t')[:1],
            output_field=MONEY,
        ),
        ZERO,
    )


class SupplierViewSet(VendorScopedMixin, viewsets.ModelViewSet):
    """The shop's suppliers, with what has been bought from each and what is still owed."""
    serializer_class = SupplierSerializer
    permission_classes = [permissions.IsAuthenticated, IsAdminUser]
    filter_backends = [filters.SearchFilter, filters.OrderingFilter]
    search_fields = ['name', 'contact_person', 'phone', 'email']
    ordering_fields = ['name', 'total_purchased', 'last_purchase_date', 'balance_due']
    ordering = ['name']

    def get_queryset(self):
        paid = Coalesce(
            Subquery(
                SupplierPayment.objects.filter(purchase__supplier=OuterRef('pk'))
                .values('purchase__supplier').annotate(t=Sum('amount')).values('t')[:1],
                output_field=MONEY,
            ),
            ZERO,
        )
        qs = Supplier.objects.all()
        active = self.request.query_params.get('is_active')
        if active in ('true', 'false'):
            qs = qs.filter(is_active=active == 'true')
        qs = qs.annotate(
            purchases_count=Count('purchases'),
            total_purchased=Coalesce(Sum('purchases__total'), ZERO),
            last_purchase_date=Max('purchases__purchase_date'),
            total_paid=paid,
        ).annotate(balance_due=F('total_purchased') - F('total_paid'))
        if self.request.query_params.get('owing') == 'true':
            qs = qs.filter(balance_due__gt=0)
        return qs.filter(vendor=current_vendor(self.request))

    def destroy(self, request, *args, **kwargs):
        supplier = self.get_object()
        if supplier.purchases.exists():
            return Response(
                {'detail': 'This supplier has purchases on record, so it cannot be deleted. Mark it inactive instead.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return super().destroy(request, *args, **kwargs)


class PurchaseViewSet(VendorScopedMixin, mixins.ListModelMixin, mixins.RetrieveModelMixin,
                      mixins.CreateModelMixin, mixins.UpdateModelMixin, viewsets.GenericViewSet):
    """
    Stock bought from suppliers. A purchase cannot be deleted or have its items changed once
    saved, because its stock has already gone onto the shelves; its paperwork can be edited.
    """
    permission_classes = [permissions.IsAuthenticated, IsAdminUser]
    filter_backends = [filters.SearchFilter, filters.OrderingFilter]
    search_fields = ['invoice_number', 'supplier__name', 'notes', 'items__product__name']
    ordering_fields = ['purchase_date', 'number', 'total']
    ordering = ['-purchase_date', '-number']

    def get_serializer_class(self):
        if self.action == 'retrieve':
            return PurchaseDetailSerializer
        if self.action == 'create':
            return NewPurchaseSerializer
        return PurchaseSerializer

    def filtered(self, qs):
        """Supplier, date and payment-status filters shared by the list and its summary."""
        p = self.request.query_params
        if p.get('supplier'):
            qs = qs.filter(supplier_id=p['supplier'])
        start, end = _date(self.request, 'start_date'), _date(self.request, 'end_date')
        if start:
            qs = qs.filter(purchase_date__gte=start)
        if end:
            qs = qs.filter(purchase_date__lte=end)
        st = p.get('payment_status')
        if st == 'paid':
            qs = qs.filter(paid__gte=F('total'))
        elif st == 'partial':
            qs = qs.filter(paid__gt=0, paid__lt=F('total'))
        elif st == 'unpaid':
            qs = qs.filter(paid=0, total__gt=0)
        elif st == 'owing':
            qs = qs.filter(paid__lt=F('total'))
        return qs

    def get_queryset(self):
        qs = (
            Purchase.objects.filter(vendor=current_vendor(self.request))
            .select_related('supplier', 'created_by')
            .annotate(paid=paid_subquery(), items_n=Count('items', distinct=True))
        )
        if self.action in ('retrieve', 'create', 'payments'):
            qs = qs.prefetch_related('items__product__images', 'payments__created_by')
        if self.action == 'list':
            qs = self.filtered(qs)
        return qs.distinct()

    def create(self, request, *args, **kwargs):
        serializer = NewPurchaseSerializer(data=request.data, context=self.get_serializer_context())
        serializer.is_valid(raise_exception=True)
        purchase = receive(vendor=current_vendor(request), user=request.user, **serializer.validated_data)
        data = PurchaseDetailSerializer(self.get_queryset().get(pk=purchase.pk), context=self.get_serializer_context()).data
        return Response(data, status=status.HTTP_201_CREATED)

    def update(self, request, *args, **kwargs):
        # PUT and PATCH both change only the fields sent (supplier, date, invoice number, notes)
        kwargs['partial'] = True
        return super().update(request, *args, **kwargs)

    @action(detail=True, methods=['post'])
    def payments(self, request, pk=None):
        """Record a payment to the supplier for this purchase."""
        purchase = self.get_object()
        balance = purchase.total - purchase.paid
        serializer = SupplierPaymentSerializer(data=request.data, context={'request': request, 'balance': balance})
        serializer.is_valid(raise_exception=True)
        serializer.save(purchase=purchase, created_by=request.user)
        data = PurchaseDetailSerializer(self.get_queryset().get(pk=purchase.pk), context=self.get_serializer_context()).data
        return Response(data, status=status.HTTP_201_CREATED)

    def _template_products(self, request):
        p = request.query_params

        def choice(name):
            """'3,5,none' -> ([3, 5], True); missing or empty -> None (any)."""
            parts = [v.strip() for v in (p.get(name) or '').split(',') if v.strip()]
            if not parts:
                return None
            return [int(v) for v in parts if v.isdigit()], importer.NONE in parts
        return importer.template_products(
            current_vendor(request), suppliers=choice('supplier'), categories=choice('category'),
            low_stock=p.get('low_stock') == 'true',
        )

    @action(detail=False, methods=['get'])
    def template_count(self, request):
        """How many products a template with these filters would list."""
        return Response({'count': self._template_products(request).count()})

    @action(detail=False, methods=['get'])
    def import_template(self, request):
        """An Excel file of the shop's products (filtered by supplier, category, low stock) with
        their SKUs filled in, ready for the quantities of a delivery."""
        data = importer.build_template(
            self._template_products(request), ShopMoney(current_vendor(request)))
        response = HttpResponse(data, content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        response['Content-Disposition'] = 'attachment; filename="purchase-template.xlsx"'
        return response

    @action(detail=False, methods=['post'])
    def import_preview(self, request):
        """Read a filled-in template (or any sheet with SKU/Product and Quantity) and return the
        purchase lines it gives. Saves nothing: the form is filled with them and saved as usual."""
        upload = request.FILES.get('file')
        if not upload:
            return Response({'error': 'Choose an Excel or CSV file to upload.'}, status=status.HTTP_400_BAD_REQUEST)
        if upload.size > 10 * 1024 * 1024:
            return Response({'error': 'The file is larger than 10 MB.'}, status=status.HTTP_400_BAD_REQUEST)
        try:
            return Response(importer.parse(upload, current_vendor(request)))
        except importer.ImportFileError as exc:
            return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)

    @action(detail=False, methods=['get'])
    def summary(self, request):
        """Totals for the list's filters, plus what is owed to all suppliers right now."""
        base = Purchase.objects.filter(vendor=current_vendor(request)).annotate(paid=paid_subquery())
        in_view = self.filtered(base)
        totals = in_view.aggregate(
            n=Count('id'), total=Coalesce(Sum('total'), ZERO), paid=Coalesce(Sum('paid'), ZERO),
        )
        owing = base.filter(paid__lt=F('total')).aggregate(
            n=Count('id'), owed=Coalesce(Sum(F('total') - F('paid'), output_field=MONEY), ZERO),
        )
        return Response({
            'count': totals['n'],
            'total': str(totals['total']),
            'paid': str(totals['paid']),
            'balance': str(totals['total'] - totals['paid']),
            'owed_all': str(owing['owed']),
            'owing_count': owing['n'],
        })
