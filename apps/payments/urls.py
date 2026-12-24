from django.urls import path

from . import views

urlpatterns = [
    path('', views.begin, name='pay'),
    path('saved-details/', views.saved_details, name='saved-payment-details'),
    path('records/', views.record_list, name='payment-records'),
    path('records/<str:key>/', views.record, name='payment-record'),
    path('all/', views.platform_list, name='platform-payments'),
    path('all/trend/', views.platform_trend, name='platform-payment-trend'),
    path('all/<str:key>/', views.platform_record, name='platform-payment'),
    path('settle/', views.settle, name='settle-payments'),
    path('latest-card/', views.latest_card, name='latest-card-payment'),
    path('<uuid:pk>/', views.detail, name='payment'),
    path('<uuid:pk>/hook/', views.hook, name='payment-hook'),
]
