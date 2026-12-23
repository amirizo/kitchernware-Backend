from rest_framework import viewsets, permissions, status, filters
from apps.inventory.movements import record as record_movement
from rest_framework.decorators import action
from rest_framework.response import Response
from django.db import transaction
from django.db.models import Sum, Count, Avg, Q
from django.utils.dateparse import parse_date
from django.utils import timezone
from datetime import datetime, timedelta
from decimal import Decimal
from .models import Sale, SaleItem
from .serializers import SaleListSerializer, SaleDetailSerializer, SaleCreateSerializer
from apps.core.permissions import IsAdminUser
from apps.core.tenancy import VendorScopedMixin, current_vendor
from apps.products.models import Product


def _query_date(request, name):
    """A YYYY-MM-DD query parameter, or None if missing or not a real date."""
    try:
        return parse_date(request.query_params.get(name) or '')
    except ValueError:
        return None


def _as_date(value):
    """A YYYY-MM-DD string as a date, or None."""
    try:
        return parse_date(value or '')
    except ValueError:
        return None


def period_summary(sales, base, start, end):
    """
    Totals of the completed sales in `sales` (every page, not just one), and the same figure for
    the equally long stretch just before it, taken from `base`, so a day compares with yesterday.
    """
    agg = sales.filter(status='completed').aggregate(revenue=Sum('total'), count=Count('id'))
    revenue = float(agg['revenue'] or 0)
    count = agg['count'] or 0
    summary = {
        'start_date': start.isoformat() if start else None,
        'end_date': end.isoformat() if end else None,
        'revenue': revenue,
        'sales': count,
        'average': round(revenue / count, 2) if count else 0,
        'previous_revenue': None,
        'change': None,  # percent; None when there is nothing to compare with
    }
    if start and end and start <= end:
        days = (end - start).days + 1
        previous = base.filter(
            status='completed',
            created_at__date__gte=start - timedelta(days=days),
            created_at__date__lte=start - timedelta(days=1),
        ).aggregate(total=Sum('total'))['total']
        previous = float(previous or 0)
        summary['previous_revenue'] = previous
        if previous:
            summary['change'] = round((revenue - previous) / previous * 100, 1)
    return summary


class SaleViewSet(VendorScopedMixin, viewsets.ModelViewSet):
    # Images and categories too: the list shows product photos and the details show each product
    queryset = Sale.objects.select_related('seller').prefetch_related(
        'items', 'items__product', 'items__product__offer', 'items__product__images', 'items__product__category',
    )
    permission_classes = [permissions.IsAuthenticated]
    filter_backends = [filters.SearchFilter, filters.OrderingFilter]
    search_fields = ['receipt_number', 'customer_name', 'customer_phone']
    ordering_fields = ['created_at', 'total', 'status']
    ordering = ['-created_at']

    def get_serializer_class(self):
        if self.action == 'list':
            return SaleListSerializer
        elif self.action == 'create':
            return SaleCreateSerializer
        return SaleDetailSerializer

    def get_queryset(self):
        user = self.request.user
        queryset = super().get_queryset()
        
        # Filter by status if provided
        status_filter = self.request.query_params.get('status')
        if status_filter:
            queryset = queryset.filter(status=status_filter)
        
        # Filter by seller if user is not admin
        if user.role != 'admin':
            queryset = queryset.filter(seller=user)
        
        # Filter by seller for admin users
        elif user.role == 'admin':
            seller_id = self.request.query_params.get('seller')
            if seller_id:
                queryset = queryset.filter(seller_id=seller_id)

        # Date range for the sales list (my_sales applies its own, period-aware range)
        if self.action == 'list':
            start = _query_date(self.request, 'start_date')
            end = _query_date(self.request, 'end_date')
            if start:
                queryset = queryset.filter(created_at__date__gte=start)
            if end:
                queryset = queryset.filter(created_at__date__lte=end)

        return queryset

    def list(self, request, *args, **kwargs):
        response = super().list(request, *args, **kwargs)
        if isinstance(response.data, dict):
            # Whose sales the comparison covers: same shop, same seller filter, any date
            base = Sale.objects.filter(vendor=current_vendor(request))
            if request.user.role != 'admin':
                base = base.filter(seller=request.user)
            elif request.query_params.get('seller'):
                base = base.filter(seller_id=request.query_params.get('seller'))
            response.data['summary'] = period_summary(
                self.filter_queryset(self.get_queryset()), base,
                _query_date(request, 'start_date'), _query_date(request, 'end_date'),
            )
        return response

    def get_permissions(self):
        # Only shop administrators can cancel, edit or delete a sale. Sellers ring sales up
        # and read their own, but cannot undo one (which would hand stock and cash back).
        if self.action in ['destroy', 'update', 'partial_update', 'cancel']:
            permission_classes = [permissions.IsAuthenticated, IsAdminUser]
        else:
            permission_classes = [permissions.IsAuthenticated]
        return [permission() for permission in permission_classes]

    def perform_update(self, serializer):
        """Ensure sellers can only update their own sales"""
        sale = self.get_object()
        user = self.request.user
        
        # Check if user is the seller or admin
        if user.role != 'admin' and sale.seller != user:
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied("You can only update your own sales.")
        
        serializer.save()

    @action(detail=False, methods=['get'])
    def my_sales(self, request):
        """Enhanced seller's sales with comprehensive filtering and analytics"""
        # Base queryset for current user
        sales = self.get_queryset().filter(seller=request.user)
        
        # Get query parameters
        period = request.query_params.get('period', 'custom')  # daily, weekly, monthly, yearly, custom
        start_date = request.query_params.get('start_date')
        end_date = request.query_params.get('end_date')
        search = request.query_params.get('search', '').strip()
        status_filter = request.query_params.get('status')
        
        # Apply search filter
        if search:
            sales = sales.filter(
                Q(receipt_number__icontains=search) |
                Q(customer_name__icontains=search) |
                Q(customer_phone__icontains=search) |
                Q(notes__icontains=search)
            )
        
        # Apply status filter
        if status_filter:
            sales = sales.filter(status=status_filter)
        
        # Apply date filtering based on period
        now = timezone.now()
        today = now.date()
        
        if period == 'daily':
            # If no dates provided, default to today
            if not start_date:
                start_date = today.isoformat()
            if not end_date:
                end_date = today.isoformat()
        elif period == 'weekly':
            # Current week
            week_start = today - timedelta(days=today.weekday())
            start_date = week_start.isoformat()
            end_date = (week_start + timedelta(days=6)).isoformat()
        elif period == 'monthly':
            # Current month
            start_date = today.replace(day=1).isoformat()
            next_month = today.replace(day=28) + timedelta(days=4)
            end_date = (next_month - timedelta(days=next_month.day)).isoformat()
        elif period == 'yearly':
            # Current year
            start_date = today.replace(month=1, day=1).isoformat()
            end_date = today.replace(month=12, day=31).isoformat()
        
        # Apply date range filter
        if start_date:
            try:
                parsed_start = parse_date(start_date)
                if parsed_start:
                    sales = sales.filter(created_at__date__gte=parsed_start)
            except ValueError:
                pass
        
        if end_date:
            try:
                parsed_end = parse_date(end_date)
                if parsed_end:
                    sales = sales.filter(created_at__date__lte=parsed_end)
            except ValueError:
                pass
        
        # Calculate comprehensive statistics
        completed_sales = sales.filter(status='completed')
        pending_sales = sales.filter(status='pending')
        cancelled_sales = sales.filter(status='cancelled')
        
        # Basic statistics
        total_sales_count = completed_sales.count()
        total_revenue = float(completed_sales.aggregate(total=Sum('total'))['total'] or 0)
        average_sale_value = float(completed_sales.aggregate(avg=Avg('total'))['avg'] or 0)
        
        # Calculate growth rate (compare with previous period)
        growth_rate = 0.0
        if start_date and end_date:
            try:
                start_parsed = parse_date(start_date)
                end_parsed = parse_date(end_date)
                if start_parsed and end_parsed:
                    period_days = (end_parsed - start_parsed).days + 1
                    previous_start = start_parsed - timedelta(days=period_days)
                    previous_end = start_parsed - timedelta(days=1)
                    
                    previous_revenue = float(
                        Sale.objects.filter(
                            seller=request.user,
                            status='completed',
                            created_at__date__gte=previous_start,
                            created_at__date__lte=previous_end
                        ).aggregate(total=Sum('total'))['total'] or 0
                    )
                    
                    if previous_revenue > 0:
                        growth_rate = ((total_revenue - previous_revenue) / previous_revenue) * 100
            except:
                growth_rate = 0.0
        
        # Payment methods overview (currently only cash, but structured for future expansion)
        payment_methods = completed_sales.values('payment_method').annotate(
            count=Count('id'),
            total_amount=Sum('total')
        )
        
        payment_methods_overview = []
        for method in payment_methods:
            payment_methods_overview.append({
                'method': method['payment_method'],
                'count': method['count'],
                'total_amount': float(method['total_amount']),
                'percentage': (method['count'] / total_sales_count * 100) if total_sales_count > 0 else 0
            })
        
        # Additional analytics
        top_selling_days = completed_sales.extra(
            select={'day': "DATE(created_at)"}
        ).values('day').annotate(
            sales_count=Count('id'),
            daily_revenue=Sum('total')
        ).order_by('-daily_revenue')[:5]
        
        # Average items per sale
        avg_items_per_sale = 0
        if total_sales_count > 0:
            total_items = SaleItem.objects.filter(
                sale__in=completed_sales
            ).aggregate(total=Sum('quantity'))['total'] or 0
            avg_items_per_sale = total_items / total_sales_count
        
        # Prepare response data
        response_data = {
            'period_info': {
                'period': period,
                'start_date': start_date,
                'end_date': end_date,
                'search_query': search,
                'status_filter': status_filter
            },
            'statistics': {
                'total_sales': total_sales_count,
                'total_revenue': total_revenue,
                'average_sale_value': round(average_sale_value, 2),
                'growth_rate': round(growth_rate, 2),
                'pending_sales': pending_sales.count(),
                'cancelled_sales': cancelled_sales.count(),
                'avg_items_per_sale': round(avg_items_per_sale, 2)
            },
            'payment_methods_overview': payment_methods_overview,
            'top_selling_days': [
                {
                    'date': day['day'],
                    'sales_count': day['sales_count'],
                    'revenue': float(day['daily_revenue'])
                }
                for day in top_selling_days
            ]
        }
        
        # Add pagination for sales list
        page = self.paginate_queryset(sales)
        if page is not None:
            serializer = SaleListSerializer(page, many=True)
            paginated_response = self.get_paginated_response(serializer.data)
            # Add analytics to paginated response
            paginated_response.data['analytics'] = response_data
            paginated_response.data['summary'] = period_summary(
                sales, Sale.objects.filter(seller=request.user),
                _as_date(start_date), _as_date(end_date),
            )
            return paginated_response
        
        # Non-paginated response
        serializer = SaleListSerializer(sales, many=True)
        return Response({
            'results': serializer.data,
            'analytics': response_data
        })

    @action(detail=True, methods=['post'])
    def complete(self, request, pk=None):
        """Complete a pending sale with cash payment"""
        sale = self.get_object()
        
        # Check if user can complete this sale
        if request.user.role != 'admin' and sale.seller != request.user:
            return Response(
                {'error': 'You can only complete your own sales'}, 
                status=status.HTTP_403_FORBIDDEN
            )
        
        if sale.status != 'pending':
            return Response(
                {'error': f'Sale is {sale.status}, cannot be completed'}, 
                status=status.HTTP_400_BAD_REQUEST
            )

        cash_received = request.data.get('cash_received')
        
        if not cash_received:
            return Response(
                {'error': 'Cash received amount is required'}, 
                status=status.HTTP_400_BAD_REQUEST
            )
        
        try:
            cash_received = Decimal(str(cash_received))
        except (ValueError, TypeError):
            return Response(
                {'error': 'Invalid cash received amount'}, 
                status=status.HTTP_400_BAD_REQUEST
            )
        
        if cash_received < sale.total:
            return Response(
                {'error': f'Cash received ({cash_received}) is less than total amount ({sale.total})'}, 
                status=status.HTTP_400_BAD_REQUEST
            )

        # Update sale with payment details
        sale.cash_received = cash_received
        sale.cash_currency = 'TZS'
        sale.cash_tendered = cash_received
        sale.change_amount = cash_received - sale.total
        sale.status = 'completed'
        sale.save()
        
        return Response({
            'message': f'Sale completed successfully. Change: TZS {sale.change_amount:,.2f}',
            'receipt_number': sale.receipt_number,
            'total': sale.total,
            'cash_received': sale.cash_received,
            'change_amount': sale.change_amount,
            'status': sale.status
        })

    @action(detail=True, methods=['post'])
    def cancel(self, request, pk=None):
        """Cancel a pending sale and restore its stock"""
        sale = self.get_object()

        # A completed sale is final: the cash has been taken and it is in the reports.
        # Only a pending (unpaid) sale can be called off, which puts its stock back.
        if sale.status != 'pending':
            return Response(
                {'error': f'Only pending sales can be cancelled; this sale is {sale.status}.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        with transaction.atomic():
            # Restore stock for all items
            for item in sale.items.all():
                product = Product.objects.select_for_update().get(id=item.product.id)
                product.stock += item.quantity
                product.save(update_fields=['stock'])
                record_movement(
                    product, 'return', item.quantity, user=request.user,
                    unit_price=item.unit_price, reference=f'Cancelled {sale.receipt_number}',
                )
            
            # Update sale status
            sale.status = 'cancelled'
            sale.save()
        
        return Response({
            'message': 'Sale cancelled and stock restored',
            'receipt_number': sale.receipt_number,
            'status': sale.status
        })

    @action(detail=False, methods=['get'])
    def stats(self, request):
        """Get sales statistics for current user or all (admin)"""
        queryset = self.get_queryset()
        
        # Filter by date range if provided
        start_date = request.query_params.get('start_date')
        end_date = request.query_params.get('end_date')
        
        if start_date:
            queryset = queryset.filter(created_at__date__gte=start_date)
        if end_date:
            queryset = queryset.filter(created_at__date__lte=end_date)
        
        # Calculate statistics
        stats = {
            'total_sales': queryset.filter(status='completed').count(),
            'total_revenue': float(queryset.filter(status='completed').aggregate(
                total=Sum('total'))['total'] or 0),
            'pending_sales': queryset.filter(status='pending').count(),
            'cancelled_sales': queryset.filter(status='cancelled').count(),
            'average_sale_value': 0
        }
        
        if stats['total_sales'] > 0:
            stats['average_sale_value'] = stats['total_revenue'] / stats['total_sales']
        
        return Response(stats)
