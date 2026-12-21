from django.db.models import QuerySet
from rest_framework.pagination import PageNumberPagination


def with_tiebreak(queryset):
    """
    Order by the row id last, so rows that tie on the sort field (e.g. products imported in the
    same second share a created_at) come in the same order on every request. Without it the
    database may order ties differently per page: a row shows up on two pages and another on none.
    """
    if not isinstance(queryset, QuerySet):
        return queryset
    ordering = list(queryset.query.order_by) or list(queryset.query.get_meta().ordering or [])
    names = {str(f).lstrip('-') for f in ordering}
    if names & {'pk', 'id'}:
        return queryset
    descending = bool(ordering) and str(ordering[0]).startswith('-')
    return queryset.order_by(*ordering, '-pk' if descending else 'pk')


class StandardResultsSetPagination(PageNumberPagination):
    page_size = 20
    page_size_query_param = 'page_size'
    max_page_size = 100

    def paginate_queryset(self, queryset, request, view=None):
        return super().paginate_queryset(with_tiebreak(queryset), request, view)
