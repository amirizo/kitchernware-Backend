import io
from rest_framework import viewsets, permissions, status, filters
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.parsers import MultiPartParser, FormParser
from django.db import models
import django_filters
from .models import Product, ProductImage
from .serializers import (
    ProductListSerializer,
    ProductDetailSerializer,
    ProductCreateUpdateSerializer,
    ProductImageSerializer
)
from .filters import ProductFilter
from . import importer
from django.http import HttpResponse
from django.core.cache import cache
from . import cache as product_cache
from apps.core.permissions import IsAdminUser
from apps.core.tenancy import VendorScopedMixin, current_vendor


class ProductViewSet(VendorScopedMixin, viewsets.ModelViewSet):
    queryset = Product.objects.select_related('category', 'supplier', 'created_by', 'offer').prefetch_related('images')
    permission_classes = [permissions.IsAuthenticated]
    filter_backends = [django_filters.rest_framework.DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_class = ProductFilter
    search_fields = ['name', 'description', 'sku', 'brand', 'barcode', 'supplier__name']
    ordering_fields = ['name', 'price', 'stock', 'created_at']
    ordering = ['-created_at']
    parser_classes = [MultiPartParser, FormParser]

    def get_serializer_class(self):
        if self.action == 'list':
            return ProductListSerializer
        elif self.action in ['create', 'update', 'partial_update']:
            return ProductCreateUpdateSerializer
        return ProductDetailSerializer

    def get_permissions(self):
        # upload_images is open to sellers too: they photograph products from their phones
        if self.action in ['create', 'update', 'partial_update', 'destroy',
                           'import_preview', 'import_commit', 'import_template', 'insights',
                           'stock', 'count_stock', 'delete_image', 'set_primary_image',
                           'archive', 'restore']:
            permission_classes = [permissions.IsAuthenticated, IsAdminUser]
        else:
            permission_classes = [permissions.IsAuthenticated]
        return [permission() for permission in permission_classes]

    def list(self, request, *args, **kwargs):
        """Product lists are cached per shop and cleared whenever a product changes (see cache.py)."""
        vendor = current_vendor(request)
        key = product_cache.list_key(vendor.id, request)
        data = cache.get(key)
        if data is not None:
            response = Response(data)
            response['X-Cache'] = 'HIT'
            return response
        response = super().list(request, *args, **kwargs)
        if response.status_code == 200:
            cache.set(key, response.data, product_cache.LIST_TTL)
        response['X-Cache'] = 'MISS'
        return response

    def filter_queryset(self, queryset):
        queryset = super().filter_queryset(queryset)
        # Archived products stay out of every list (and so off the POS) unless asked for with is_active
        if self.action == 'list' and 'is_active' not in self.request.query_params:
            queryset = queryset.filter(is_active=True)
        return queryset

    @action(detail=True, methods=['post'])
    def archive(self, request, pk=None):
        """Take a product out of sale and out of the lists, keeping its sales, purchases and photos."""
        return self._set_active(False)

    @action(detail=True, methods=['post'])
    def restore(self, request, pk=None):
        """Bring an archived product back."""
        return self._set_active(True)

    def _set_active(self, active):
        product = self.get_object()
        product.is_active = active
        product.save(update_fields=['is_active', 'updated_at'])
        return Response({'id': product.id, 'is_active': active})

    def destroy(self, request, *args, **kwargs):
        try:
            return super().destroy(request, *args, **kwargs)
        except models.ProtectedError:
            if self.get_object().sale_items.exists():
                reason = "This product has been sold, so it can't be deleted."
            else:
                reason = "This product is on a supplier purchase, so it can't be deleted."
            return Response({'error': reason}, status=status.HTTP_409_CONFLICT)

    @action(detail=False, methods=['get'])
    def low_stock(self, request):
        low_stock_products = self.get_queryset().filter(is_active=True, stock__lte=models.F('min_stock'))
        serializer = ProductListSerializer(low_stock_products, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=['get'])
    def analytics(self, request):
        if not IsAdminUser().has_permission(request, self):
            self.permission_denied(request)

        products = self.get_queryset().filter(is_active=True)
        total_products = products.count()
        total_selling_value = sum(p.price * p.stock for p in products) if products else 0
        total_cost_value = sum(p.cost_price * p.stock for p in products) if products else 0
        total_profit_value = total_selling_value - total_cost_value

        analytics = {
            'total_products': total_products,
            'total_selling_value': total_selling_value,
            'total_cost_value': total_cost_value,
            'total_profit_value': total_profit_value,
            'low_stock_count': products.filter(stock__lte=models.F('min_stock')).count(),
            'out_of_stock_count': products.filter(stock=0).count(),
        }
        return Response(analytics)

    @action(detail=True, methods=['post'])
    def upload_images(self, request, pk=None):
        product = self.get_object()
        images = request.FILES.getlist('images')

        if not images:
            return Response({'error': 'No images provided'}, status=status.HTTP_400_BAD_REQUEST)

        # primary=if_none (the "Add photos" flow): only set a main picture when the product has none.
        # Default: the first uploaded image becomes the main picture.
        make_primary = True
        if request.data.get('primary') == 'if_none':
            make_primary = not product.images.filter(is_primary=True).exists()

        uploaded_images = []
        for idx, image in enumerate(images):
            product_image = ProductImage.objects.create(
                product=product,
                image=image,
                is_primary=make_primary and idx == 0
            )
            uploaded_images.append(product_image)

        serializer = ProductImageSerializer(uploaded_images, many=True)
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['delete'], url_path=r'images/(?P<image_id>\d+)')
    def delete_image(self, request, pk=None, image_id=None):
        """Remove one photo (admins). If it was the main picture, the newest remaining photo takes over."""
        product = self.get_object()
        image = product.images.filter(pk=image_id).first()
        if not image:
            return Response({'error': 'Photo not found.'}, status=status.HTTP_404_NOT_FOUND)
        was_primary = image.is_primary
        image.image.delete(save=False)
        image.delete()
        if was_primary:
            replacement = product.images.order_by('-created_at').first()
            if replacement:
                replacement.is_primary = True
                replacement.save(update_fields=['is_primary'])
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=['post'], url_path=r'images/(?P<image_id>\d+)/primary')
    def set_primary_image(self, request, pk=None, image_id=None):
        """Make one photo the main picture (admins)."""
        product = self.get_object()
        image = product.images.filter(pk=image_id).first()
        if not image:
            return Response({'error': 'Photo not found.'}, status=status.HTTP_404_NOT_FOUND)
        product.images.exclude(pk=image.pk).update(is_primary=False)
        if not image.is_primary:
            image.is_primary = True
            image.save(update_fields=['is_primary'])
        return Response(ProductImageSerializer(image, context={'request': request}).data)

    @action(detail=False, methods=['get'])
    def barcode(self, request):
        """Look up one product by its barcode (what a scanner types). Sellers may use this too."""
        code = (request.query_params.get('code') or '').strip()
        if not code:
            return Response({'error': 'Provide a barcode in ?code='}, status=status.HTTP_400_BAD_REQUEST)
        product = self.get_queryset().filter(barcode=code).first() or self.get_queryset().filter(sku=code).first()
        if not product:
            return Response({'error': f'No product has barcode {code}'}, status=status.HTTP_404_NOT_FOUND)
        if not product.is_active:
            return Response({'error': f'{product.name} is archived.'}, status=status.HTTP_404_NOT_FOUND)
        return Response(ProductDetailSerializer(product, context={'request': request}).data)

    def _import_file(self, request):
        upload = request.FILES.get('file')
        if not upload:
            raise importer.ImportFileError('Choose an Excel file to upload.')
        if upload.size > 10 * 1024 * 1024:
            raise importer.ImportFileError('The file is larger than 10 MB.')
        return importer.parse(upload, current_vendor(request))

    @action(detail=True, methods=['get'])
    def insights(self, request, pk=None):
        """Sales performance, 30-day revenue trend, recent sales and stock movements for one product."""
        from datetime import timedelta
        from django.db.models import Count, DecimalField, ExpressionWrapper, F, Max, Sum
        from django.db.models.functions import Coalesce, TruncDate
        from django.utils import timezone
        from apps.inventory.models import InventoryTransaction
        from apps.sales.models import SaleItem

        product = self.get_object()
        money = DecimalField(max_digits=14, decimal_places=2)
        items = SaleItem.objects.filter(product=product, sale__status='completed')
        cost = ExpressionWrapper(F('quantity') * Coalesce(F('unit_cost'), F('product__cost_price')), output_field=money)
        agg = items.aggregate(
            units=Coalesce(Sum('quantity'), 0),
            revenue=Coalesce(Sum('total_price', output_field=money), 0, output_field=money),
            cost=Coalesce(Sum(cost), 0, output_field=money),
            sales=Count('sale', distinct=True),
            last=Max('sale__created_at'),
        )
        revenue, cogs = float(agg['revenue']), float(agg['cost'])

        today = timezone.localdate()
        start = today - timedelta(days=29)
        by_day = {
            r['d']: (float(r['rev'] or 0), r['qty'] or 0)
            for r in items.filter(sale__created_at__date__gte=start)
            .annotate(d=TruncDate('sale__created_at')).values('d')
            .annotate(rev=Sum('total_price'), qty=Sum('quantity'))
        }
        trend = []
        for i in range(30):
            d = start + timedelta(days=i)
            rev, qty = by_day.get(d, (0.0, 0))
            trend.append({'period': d.isoformat(), 'revenue': rev, 'count': qty})

        recent_sales = [
            {
                'date': it.sale.created_at.isoformat(),
                'receipt': it.sale.receipt_number,
                'quantity': it.quantity,
                'unit_price': float(it.unit_price),
                'total': float(it.total_price),
                'seller': it.sale.seller.get_full_name() or it.sale.seller.email,
            }
            for it in items.select_related('sale', 'sale__seller').order_by('-sale__created_at')[:8]
        ]
        movements = [
            {
                'date': t.created_at.isoformat(),
                'type': t.transaction_type,
                'type_label': t.get_transaction_type_display(),
                'quantity': t.quantity,
                'reference': t.reference_number,
                'by': (t.created_by.get_full_name() or t.created_by.email) if t.created_by else '',
            }
            for t in InventoryTransaction.objects.filter(product=product).select_related('created_by').order_by('-created_at')[:8]
        ]
        return Response({
            'totals': {
                'units_sold': agg['units'],
                'revenue': revenue,
                'cost': cogs,
                'gross_profit': revenue - cogs,
                'sales_count': agg['sales'],
                'last_sold': agg['last'].isoformat() if agg['last'] else None,
            },
            'trend': trend,
            'recent_sales': recent_sales,
            'movements': movements,
        })

    @action(detail=True, methods=['get'])
    def stock(self, request, pk=None):
        """Stock position for one product: level over the last 30 days, sales pace and days of cover."""
        from datetime import datetime, time, timedelta
        from django.db.models import Count, Sum
        from django.utils import timezone
        from apps.inventory.models import InventoryTransaction
        from apps.sales.models import SaleItem

        product = self.get_object()
        today = timezone.localdate()
        start = today - timedelta(days=29)
        tz = timezone.get_current_timezone()

        def signed(t):
            if t.transaction_type in ('purchase', 'return'):
                return abs(t.quantity)
            if t.transaction_type == 'sale':
                return -abs(t.quantity)
            return t.quantity  # adjustment: already signed

        window_start = timezone.make_aware(datetime.combine(start, time.min), tz)
        recent = list(InventoryTransaction.objects.filter(product=product, created_at__gte=window_start).only('transaction_type', 'quantity', 'created_at'))
        # Walk back from today's stock: level at the end of day D = now minus everything after D
        level = []
        for i in range(30):
            d = start + timedelta(days=i)
            end_of_day = timezone.make_aware(datetime.combine(d, time.max), tz)
            later = sum(signed(t) for t in recent if t.created_at > end_of_day)
            level.append({'date': d.isoformat(), 'stock': product.stock - later})

        sold_30 = SaleItem.objects.filter(
            product=product, sale__status='completed', sale__created_at__gte=window_start
        ).aggregate(u=Sum('quantity'))['u'] or 0
        per_day = sold_30 / 30
        counts = {
            r['transaction_type']: r['n']
            for r in InventoryTransaction.objects.filter(product=product).values('transaction_type').annotate(n=Count('id'))
        }
        last_count = (
            InventoryTransaction.objects.filter(product=product, transaction_type='adjustment')
            .order_by('-created_at').values_list('created_at', flat=True).first()
        )
        return Response({
            'stock': product.stock,
            'min_stock': product.min_stock,
            'max_stock': product.max_stock,
            'unit': product.unit,
            'stock_value': float(product.price) * product.stock,
            'cost_value': float(product.cost_price or 0) * product.stock,
            'sold_30_days': sold_30,
            'per_day': per_day,
            'days_of_cover': round(product.stock / per_day, 1) if per_day else None,
            'level': level,
            'movement_counts': counts,
            'last_counted': last_count.isoformat() if last_count else None,
        })

    @action(detail=True, methods=['post'])
    def count_stock(self, request, pk=None):
        """Set stock to a physical count. Records the difference as an adjustment with the reason."""
        from django.db import transaction
        from apps.inventory.movements import record

        try:
            counted = int(str(request.data.get('counted', '')).strip())
        except ValueError:
            return Response({'counted': ['Enter a whole number.']}, status=400)
        if counted < 0:
            return Response({'counted': ['Stock cannot be negative.']}, status=400)
        reason = str(request.data.get('reason', '')).strip()[:200]

        with transaction.atomic():
            product = Product.objects.select_for_update().get(pk=self.get_object().pk)
            before = product.stock
            if counted != before:
                product.stock = counted
                product.save(update_fields=['stock', 'updated_at'])
                record(
                    product, 'adjustment', counted - before, user=request.user,
                    reference=reason or 'Stock count', notes=f'{before} -> {counted}',
                )
        return Response({'stock': counted, 'change': counted - before})

    @action(detail=False, methods=['post'])
    def import_preview(self, request):
        """Validate an Excel/CSV file and report what would happen to each row. Writes nothing."""
        try:
            rows = self._import_file(request)
        except importer.ImportFileError as exc:
            return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        summary = {
            'total': len(rows),
            'create': sum(r['action'] == 'create' for r in rows),
            'error': sum(r['action'] == 'error' for r in rows),
            'new_categories': importer.new_category_names(rows),
            'new_suppliers': importer.new_supplier_names(rows),
        }
        return Response({'summary': summary, 'rows': [importer.serialize_row(r) for r in rows]})

    @action(detail=False, methods=['post'])
    def import_commit(self, request):
        """Create a product for every valid row in the file. Rows with errors are skipped.
        Categories and suppliers in the file that don't exist yet are created."""
        try:
            rows = self._import_file(request)
        except importer.ImportFileError as exc:
            return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        created, new_categories, new_suppliers = importer.commit(rows, request.user, current_vendor(request))
        return Response({
            'created': len(created),
            'skipped': sum(1 for r in rows if r['errors']),
            'categories_created': [c.name for c in new_categories],
            'suppliers_created': [s.name for s in new_suppliers],
            'created_products': ProductListSerializer(created, many=True, context={'request': request}).data,
        }, status=status.HTTP_201_CREATED)

    @action(detail=False, methods=['get'])
    def import_template(self, request):
        """A ready-to-fill Excel file with the expected columns."""
        from openpyxl import Workbook
        from openpyxl.styles import Font
        from apps.vendors.money import ShopMoney
        money = ShopMoney(current_vendor(request))
        wb = Workbook()
        ws = wb.active
        ws.title = 'Products'
        ws.append(['Date', 'Category', 'Supplier', 'Product description', 'Units', 'Price', 'Quantity', 'Sale price'])
        for c in ws[1]:
            c.font = Font(bold=True)
        ws.append(['2026-12-01', 'Shoes', 'Kariakoo Wholesale', 'Canvas shoes - White, size 42', 'pcs',
                   float(money.show(30000)), 12, float(money.show(45000))])
        for col, width in zip('ABCDEFGH', (12, 16, 22, 50, 8, 12, 10, 12)):
            ws.column_dimensions[col].width = width
        buf = io.BytesIO()
        wb.save(buf)
        response = HttpResponse(buf.getvalue(), content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        response['Content-Disposition'] = 'attachment; filename="product-import-template.xlsx"'
        return response
