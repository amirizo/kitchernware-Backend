from rest_framework import viewsets, permissions, status, filters
from rest_framework.decorators import action
from rest_framework.response import Response
from django.db import transaction
from django.db.models import Sum, Count
from decimal import Decimal
from .models import Sale, SaleItem
from .serializers import SaleListSerializer, SaleDetailSerializer, SaleCreateSerializer
from apps.core.permissions import IsAdminUser, IsSellerOrAdmin
from apps.products.models import Product


class SaleViewSet(viewsets.ModelViewSet):
    queryset = Sale.objects.select_related('seller').prefetch_related('items', 'items__product')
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
        
        return queryset

    def get_permissions(self):
        if self.action in ['destroy']:
            permission_classes = [permissions.IsAuthenticated, IsAdminUser]
        elif self.action in ['update', 'partial_update']:
            permission_classes = [permissions.IsAuthenticated, IsSellerOrAdmin]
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
        """Get current seller's sales"""
        sales = self.get_queryset().filter(seller=request.user)
        
        # Add pagination
        page = self.paginate_queryset(sales)
        if page is not None:
            serializer = SaleListSerializer(page, many=True)
            return self.get_paginated_response(serializer.data)
        
        serializer = SaleListSerializer(sales, many=True)
        return Response(serializer.data)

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
        """Cancel a sale and restore stock"""
        sale = self.get_object()
        
        # Check permissions
        if request.user.role != 'admin' and sale.seller != request.user:
            return Response(
                {'error': 'You can only cancel your own sales'}, 
                status=status.HTTP_403_FORBIDDEN
            )
        
        if sale.status not in ['pending', 'completed']:
            return Response(
                {'error': f'Cannot cancel {sale.status} sale'}, 
                status=status.HTTP_400_BAD_REQUEST
            )

        with transaction.atomic():
            # Restore stock for all items
            for item in sale.items.all():
                product = Product.objects.select_for_update().get(id=item.product.id)
                product.stock += item.quantity
                product.save(update_fields=['stock'])
            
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
