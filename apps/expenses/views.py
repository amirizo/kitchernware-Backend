from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework import viewsets, permissions, filters, status
import django_filters
from apps.core.permissions import IsAdminUser
from apps.core.tenancy import VendorScopedMixin, current_vendor
from .models import BUILT_IN_CATEGORIES, Expense, ExpenseCategory
from .serializers import ExpenseCategorySerializer, ExpenseSerializer


class ExpenseFilter(django_filters.FilterSet):
    start_date = django_filters.DateFilter(field_name='date', lookup_expr='gte')
    end_date = django_filters.DateFilter(field_name='date', lookup_expr='lte')

    class Meta:
        model = Expense
        fields = ['category', 'start_date', 'end_date']


class ExpenseViewSet(VendorScopedMixin, viewsets.ModelViewSet):
    queryset = Expense.objects.all()
    serializer_class = ExpenseSerializer
    permission_classes = [permissions.IsAuthenticated, IsAdminUser]
    filter_backends = [django_filters.rest_framework.DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_class = ExpenseFilter
    search_fields = ['description']
    ordering_fields = ['date', 'amount']

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user, vendor=current_vendor(self.request))

    @action(detail=False, methods=['get', 'post'])
    def categories(self, request):
        """GET: built-in categories plus the shop's own. POST {name}: add a category."""
        vendor = current_vendor(request)
        if request.method == 'POST':
            serializer = ExpenseCategorySerializer(data=request.data, context={'request': request})
            serializer.is_valid(raise_exception=True)
            cat = serializer.save(vendor=vendor)
            return Response({'id': cat.id, 'value': cat.name, 'label': cat.name, 'custom': True}, status=status.HTTP_201_CREATED)
        built_in = [{'id': None, 'value': k, 'label': l, 'custom': False} for k, l in BUILT_IN_CATEGORIES]
        from django.db.models import Count

        used = dict(
            Expense.objects.filter(vendor=vendor).values('category').annotate(n=Count('id')).values_list('category', 'n')
        )
        custom = [{'id': c.id, 'value': c.name, 'label': c.name, 'custom': True, 'expense_count': used.get(c.name, 0)}
                  for c in ExpenseCategory.objects.filter(vendor=vendor)]
        # "Other" stays last
        return Response(built_in[:-1] + custom + built_in[-1:])

    @action(detail=False, methods=['put', 'patch', 'delete'], url_path=r'categories/(?P<category_id>\d+)')
    def category_detail(self, request, category_id=None):
        """PUT/PATCH {name}: rename a shop's own category (its expenses follow). DELETE: remove it while unused."""
        from django.db import transaction

        cat = ExpenseCategory.objects.filter(vendor=current_vendor(request), pk=category_id).first()
        if not cat:
            return Response({'error': 'Category not found.'}, status=status.HTTP_404_NOT_FOUND)
        expenses = Expense.objects.filter(vendor_id=cat.vendor_id, category=cat.name)

        if request.method in ('PUT', 'PATCH'):
            serializer = ExpenseCategorySerializer(cat, data=request.data, partial=True, context={'request': request})
            serializer.is_valid(raise_exception=True)
            with transaction.atomic():
                old = cat.name
                cat = serializer.save()
                Expense.objects.filter(vendor_id=cat.vendor_id, category=old).update(category=cat.name)
            return Response({'id': cat.id, 'value': cat.name, 'label': cat.name, 'custom': True})

        used = expenses.count()
        if used:
            return Response(
                {'error': f'{used} expense{" uses" if used == 1 else "s use"} this category. Move them to another category first.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        cat.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=['get'])
    def context(self, request, pk=None):
        """How one expense fits in: its month, its category's last 12 months, and similar expenses."""
        from datetime import date, timedelta
        from django.db.models import Count, Sum
        from django.db.models.functions import TruncMonth

        expense = self.get_object()
        d = expense.date
        month_start = d.replace(day=1)
        next_month = (month_start.replace(day=28) + timedelta(days=4)).replace(day=1)
        shop = Expense.objects.filter(vendor_id=expense.vendor_id)
        same_cat = shop.filter(category=expense.category)

        month_all = shop.filter(date__gte=month_start, date__lt=next_month).aggregate(total=Sum('amount'), n=Count('id'))
        month_cat = same_cat.filter(date__gte=month_start, date__lt=next_month).aggregate(total=Sum('amount'), n=Count('id'))

        # 12 calendar months ending with the expense's month, empty months as 0
        first = date(month_start.year - (1 if month_start.month <= 11 else 0), (month_start.month - 12) % 12 + 1, 1)
        found = {
            r['m'].date() if hasattr(r['m'], 'date') else r['m']: (float(r['t'] or 0), r['n'])
            for r in same_cat.filter(date__gte=first, date__lt=next_month)
            .annotate(m=TruncMonth('date')).values('m').annotate(t=Sum('amount'), n=Count('id'))
        }
        trend, cur = [], first
        for _ in range(12):
            t, n = found.get(cur, (0.0, 0))
            trend.append({'period': cur.isoformat(), 'revenue': t, 'count': n})
            cur = (cur.replace(day=28) + timedelta(days=4)).replace(day=1)
        active = [p['revenue'] for p in trend if p['revenue']]

        similar = [
            {'id': e.id, 'date': e.date.isoformat(), 'description': e.description, 'amount': float(e.amount)}
            for e in same_cat.exclude(pk=expense.pk).order_by('-date', '-created_at')[:8]
        ]
        by = expense.created_by
        return Response({
            'recorded_by': (by.get_full_name() or by.email) if by else None,
            'month': {
                'start': month_start.isoformat(),
                'total': float(month_all['total'] or 0),
                'count': month_all['n'],
                'category_total': float(month_cat['total'] or 0),
                'category_count': month_cat['n'],
            },
            'category_monthly_average': sum(active) / len(active) if active else 0,
            'trend': trend,
            'similar': similar,
        })

