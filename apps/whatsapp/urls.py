from django.urls import path

from . import views

urlpatterns = [
    path('', views.overview, name='whatsapp'),
    path('recipients/', views.add_recipient, name='whatsapp-add'),
    path('recipients/<int:pk>/', views.recipient_detail, name='whatsapp-recipient'),
    path('recipients/<int:pk>/confirm/', views.confirm_recipient, name='whatsapp-confirm'),
    path('recipients/<int:pk>/test/', views.test_recipient, name='whatsapp-test'),
    path('platform/', views.platform, name='whatsapp-platform'),
    path('shops/<int:vendor_id>/', views.shop, name='whatsapp-shop'),
]
