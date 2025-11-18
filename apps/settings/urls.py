from django.urls import path
from . import views

urlpatterns = [
    # User Profile Management
    path('profile/', views.get_user_profile, name='get_user_profile'),
    path('profile/update/', views.update_user_profile, name='update_user_profile'),
    
    # User Preferences
    path('preferences/', views.user_preferences, name='user_preferences'),
    
    # Password Management
    path('change-password/', views.change_password, name='change_password'),
    path('reset-password/', views.reset_user_password, name='reset_user_password'),
    
    # System Settings (Admin only)
    path('system/', views.system_settings, name='system_settings'),
    path('system/update/', views.update_system_setting, name='update_system_setting'),
    
    # Session Management
    path('sessions/', views.user_sessions, name='user_sessions'),
    path('sessions/terminate/', views.terminate_session, name='terminate_session'),
    
    # Application Info
    path('app-info/', views.application_info, name='application_info'),
    path('security/', views.security_overview, name='security_overview'),
]
