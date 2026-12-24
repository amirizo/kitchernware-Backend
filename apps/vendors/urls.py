from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .subscription_views import cancel_payment, own_subscription, plan, public_plan, shop_payments, shop_subscription
from .views import PlatformUserDetail, PlatformUserList, VendorViewSet, current_shop

router = DefaultRouter()
router.register(r'', VendorViewSet, basename='vendor')

urlpatterns = [
    # Before the router, so "current", "users" and "plan" are not read as a vendor id
    path('current/', current_shop, name='current-shop'),
    path('current/subscription/', own_subscription, name='own-subscription'),
    path('users/', PlatformUserList.as_view(), name='platform-users'),
    path('users/<int:pk>/', PlatformUserDetail.as_view(), name='platform-user'),
    path('plan/', plan, name='plan'),
    path('plan/public/', public_plan, name='public-plan'),
    path('<int:vendor_id>/subscription/', shop_subscription, name='shop-subscription'),
    path('<int:vendor_id>/payments/', shop_payments, name='shop-payments'),
    path('<int:vendor_id>/payments/<int:payment_id>/cancel/', cancel_payment, name='cancel-payment'),
    path('', include(router.urls)),
]
