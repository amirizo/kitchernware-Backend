from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import VendorViewSet, current_shop

router = DefaultRouter()
router.register(r'', VendorViewSet, basename='vendor')

urlpatterns = [
    # Before the router, so "current" is not read as a vendor id
    path('current/', current_shop, name='current-shop'),
    path('', include(router.urls)),
]
