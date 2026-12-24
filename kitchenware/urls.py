from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView, SpectacularRedocView

urlpatterns = [
    path('admin/', admin.site.urls),
    
    # API Documentation
    path('api/schema/', SpectacularAPIView.as_view(), name='schema'),
    path('api/docs/', SpectacularSwaggerView.as_view(url_name='schema'), name='swagger-ui'),
    path('api/redoc/', SpectacularRedocView.as_view(url_name='schema'), name='redoc'),
    
    # API Routes
    path('api/', include([
        path('auth/', include('apps.authentication.urls')),
        path('vendors/', include('apps.vendors.urls')),
        path('users/', include('apps.users.urls')),
        path('products/', include('apps.products.urls')),
        path('categories/', include('apps.categories.urls')),
        path('sales/', include('apps.sales.urls')),
        path('inventory/', include('apps.inventory.urls')),
        path('reports/', include('apps.reports.urls')),
        path('settings/', include('apps.settings.urls')),
        path('notifications/', include('apps.notifications.urls')),
        path('expenses/', include('apps.expenses.urls')),
        path('purchases/', include('apps.purchases.urls')),
        path('offers/', include('apps.offers.urls')),
        path('whatsapp/', include('apps.whatsapp.urls')),
        path('payments/', include('apps.payments.urls')),
    ])),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
    urlpatterns += static(settings.STATIC_URL, document_root=settings.STATIC_ROOT)
