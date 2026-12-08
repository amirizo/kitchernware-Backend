from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import PurchaseViewSet, SupplierViewSet

router = DefaultRouter()
# Before the purchases route, so "suppliers" is not read as a purchase id
router.register(r'suppliers', SupplierViewSet, basename='supplier')
router.register(r'', PurchaseViewSet, basename='purchase')

urlpatterns = [path('', include(router.urls))]
