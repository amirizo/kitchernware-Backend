from rest_framework import status, permissions
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response
from rest_framework.views import APIView
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from django.conf import settings as django_settings
from apps.core.permissions import IsAdminUser
from apps.core.tenancy import current_vendor
from apps.users.security import password_changed, set_new_password
from .models import SystemSettings, UserPreferences, UserSession, PasswordHistory
from .serializers import (
    SystemSettingsSerializer, UserPreferencesSerializer, ChangePasswordSerializer,
    ResetPasswordSerializer, UserSessionSerializer, UpdateProfileSerializer
)
import logging

User = get_user_model()
logger = logging.getLogger(__name__)


@api_view(['GET'])
@permission_classes([permissions.IsAuthenticated])
def get_user_profile(request):
    """Get current user profile information"""
    user = request.user
    
    # Get or create user preferences
    preferences, created = UserPreferences.objects.get_or_create(user=user)
    
    profile_data = {
        'id': user.id,
        'username': user.username,
        'email': user.email,
        'first_name': user.first_name,
        'last_name': user.last_name,
        'full_name': user.get_full_name(),
        'phone': user.phone,
        'address': user.address,
        'role': user.role,
        'avatar': user.avatar.url if user.avatar else None,
        'date_joined': user.date_joined,
        'last_login': user.last_login,
        'is_active': user.is_active,
        'two_factor': user.two_factor,
        'employee_id': user.employee_id,
        'department': user.department,
        'vendor': {'id': user.vendor.id, 'name': user.vendor.name, 'slug': user.vendor.slug} if user.vendor_id else None,
        'preferences': UserPreferencesSerializer(preferences).data
    }
    
    return Response(profile_data)


@api_view(['PUT', 'PATCH'])
@permission_classes([permissions.IsAuthenticated])
def update_user_profile(request):
    """Update current user profile"""
    user = request.user
    serializer = UpdateProfileSerializer(user, data=request.data, partial=True)
    
    if serializer.is_valid():
        serializer.save()
        
        # Log profile update
        logger.info(f"User {user.username} updated profile")
        
        return Response({
            'success': True,
            'message': 'Profile updated successfully',
            'data': serializer.data
        })
    
    return Response({
        'success': False,
        'errors': serializer.errors
    }, status=status.HTTP_400_BAD_REQUEST)


@api_view(['GET', 'PUT', 'PATCH'])
@permission_classes([permissions.IsAuthenticated])
def user_preferences(request):
    """Get or update user preferences"""
    user = request.user
    preferences, created = UserPreferences.objects.get_or_create(user=user)
    
    if request.method == 'GET':
        serializer = UserPreferencesSerializer(preferences)
        return Response({
            'success': True,
            'data': serializer.data
        })
    
    elif request.method in ['PUT', 'PATCH']:
        serializer = UserPreferencesSerializer(
            preferences, 
            data=request.data, 
            partial=request.method == 'PATCH'
        )
        
        if serializer.is_valid():
            serializer.save()
            
            # Log preferences update
            logger.info(f"User {user.username} updated preferences")
            
            return Response({
                'success': True,
                'message': 'Preferences updated successfully',
                'data': serializer.data
            })
        
        return Response({
            'success': False,
            'errors': serializer.errors
        }, status=status.HTTP_400_BAD_REQUEST)


@api_view(['POST'])
@permission_classes([permissions.IsAuthenticated])
def change_password(request):
    """Change user password"""
    serializer = ChangePasswordSerializer(data=request.data, context={'request': request})
    
    if serializer.is_valid():
        user = request.user
        new_password = serializer.validated_data['new_password']
        
        # Get client info for logging
        ip_address = request.META.get('REMOTE_ADDR')
        user_agent = request.META.get('HTTP_USER_AGENT', '')
        
        with transaction.atomic():
            # Save old password to history
            PasswordHistory.objects.create(
                user=user,
                password_hash=user.password,
                ip_address=ip_address,
                user_agent=user_agent
            )
            
            # Set new password
            user.set_password(new_password)
            user.save()
            
            # Clean old password history (keep last 10)
            old_passwords = PasswordHistory.objects.filter(user=user).order_by('-created_at')[10:]
            PasswordHistory.objects.filter(id__in=[p.id for p in old_passwords]).delete()
        
        # Log password change
        password_changed(user)
        logger.info(f"User {user.username} changed password from IP {ip_address}")
        
        return Response({
            'success': True,
            'message': 'Password changed successfully'
        })
    
    return Response({
        'success': False,
        'errors': serializer.errors
    }, status=status.HTTP_400_BAD_REQUEST)


@api_view(['POST'])
@permission_classes([permissions.IsAuthenticated, IsAdminUser])
def reset_user_password(request):
    """Reset user password (admin only)"""
    serializer = ResetPasswordSerializer(data=request.data)
    
    if serializer.is_valid():
        user_id = serializer.validated_data['user_id']
        new_password = serializer.validated_data['new_password']
        force_change = serializer.validated_data['force_change']
        
        try:
            # Only members of the admin's own shop
            target_user = User.objects.get(id=user_id, vendor=current_vendor(request))
            
            # Get client info for logging
            ip_address = request.META.get('REMOTE_ADDR')
            user_agent = request.META.get('HTTP_USER_AGENT', '')
            
            with transaction.atomic():
                # Save old password to history
                PasswordHistory.objects.create(
                    user=target_user,
                    password_hash=target_user.password,
                    ip_address=ip_address,
                    user_agent=f"Reset by admin: {request.user.username}"
                )
                
                # Set new password
                set_new_password(target_user, new_password, by_admin=True)
                if force_change:
                    # Force user to change password on next login
                    target_user.last_login = None
                target_user.save()
            
            # Log password reset
            logger.warning(f"Admin {request.user.username} reset password for user {target_user.username}")
            
            return Response({
                'success': True,
                'message': f'Password reset successfully for user {target_user.get_full_name()}'
            })
            
        except User.DoesNotExist:
            return Response({
                'success': False,
                'error': 'User not found'
            }, status=status.HTTP_404_NOT_FOUND)
    
    return Response({
        'success': False,
        'errors': serializer.errors
    }, status=status.HTTP_400_BAD_REQUEST)


@api_view(['GET'])
@permission_classes([permissions.IsAuthenticated, IsAdminUser])
def system_settings(request):
    """Get system settings (admin only)"""
    category = request.query_params.get('category')
    public_only = request.query_params.get('public_only', 'false').lower() == 'true'
    
    queryset = SystemSettings.objects.filter(vendor=current_vendor(request))
    
    if category:
        queryset = queryset.filter(category=category)
    
    if public_only or request.user.role != 'admin':
        queryset = queryset.filter(is_public=True)
    
    serializer = SystemSettingsSerializer(queryset, many=True)
    
    return Response({
        'success': True,
        'data': serializer.data
    })


@api_view(['POST'])
@permission_classes([permissions.IsAuthenticated, IsAdminUser])
def update_system_setting(request):
    """Update or create system setting (admin only)"""
    key = request.data.get('key')
    if not key:
        return Response({
            'success': False,
            'error': 'Setting key is required'
        }, status=status.HTTP_400_BAD_REQUEST)
    
    setting, created = SystemSettings.objects.get_or_create(
        vendor=current_vendor(request),
        key=key,
        defaults={'updated_by': request.user}
    )
    
    serializer = SystemSettingsSerializer(
        setting, 
        data=request.data, 
        partial=not created
    )
    
    if serializer.is_valid():
        setting = serializer.save(updated_by=request.user)
        
        # Log setting change
        action = 'created' if created else 'updated'
        logger.info(f"Admin {request.user.username} {action} system setting: {key}")
        
        return Response({
            'success': True,
            'message': f'Setting {"created" if created else "updated"} successfully',
            'data': serializer.data
        })
    
    return Response({
        'success': False,
        'errors': serializer.errors
    }, status=status.HTTP_400_BAD_REQUEST)


@api_view(['GET'])
@permission_classes([permissions.IsAuthenticated])
def user_sessions(request):
    """Get user active sessions"""
    user = request.user
    
    # Admin can view any user's sessions
    if request.user.role == 'admin':
        user_id = request.query_params.get('user_id')
        if user_id:
            try:
                user = User.objects.get(id=user_id, vendor=current_vendor(request))
            except User.DoesNotExist:
                return Response({
                    'success': False,
                    'error': 'User not found'
                }, status=status.HTTP_404_NOT_FOUND)
    
    sessions = UserSession.objects.filter(user=user, is_active=True)
    serializer = UserSessionSerializer(sessions, many=True, context={'request': request})
    
    return Response({
        'success': True,
        'data': serializer.data
    })


@api_view(['POST'])
@permission_classes([permissions.IsAuthenticated])
def terminate_session(request):
    """Terminate a user session"""
    session_id = request.data.get('session_id')
    
    if not session_id:
        return Response({
            'success': False,
            'error': 'Session ID is required'
        }, status=status.HTTP_400_BAD_REQUEST)
    
    try:
        session = UserSession.objects.get(id=session_id)
        
        # Users can only terminate their own sessions; admins can terminate any in their shop
        is_shop_admin = request.user.role == 'admin' and session.user.vendor_id == request.user.vendor_id
        if not is_shop_admin and session.user != request.user:
            return Response({
                'success': False,
                'error': 'Permission denied'
            }, status=status.HTTP_403_FORBIDDEN)
        
        # Don't allow terminating current session through API
        current_session_key = request.session.session_key
        if session.session_key == current_session_key:
            return Response({
                'success': False,
                'error': 'Cannot terminate current session'
            }, status=status.HTTP_400_BAD_REQUEST)
        
        session.is_active = False
        session.save()
        
        # Log session termination
        logger.info(f"User {request.user.username} terminated session {session_id}")
        
        return Response({
            'success': True,
            'message': 'Session terminated successfully'
        })
        
    except UserSession.DoesNotExist:
        return Response({
            'success': False,
            'error': 'Session not found'
        }, status=status.HTTP_404_NOT_FOUND)


@api_view(['GET'])
@permission_classes([permissions.IsAuthenticated])
def application_info(request):
    """Get application information and settings"""
    # Public system settings
    public_settings = SystemSettings.objects.filter(is_public=True, vendor_id=request.user.vendor_id)
    settings_dict = {setting.key: setting.get_value() for setting in public_settings}
    
    app_info = {
        'application': {
            'name': 'KitchenWare Management System',
            'version': '1.0.0',
            'environment': getattr(django_settings, 'ENVIRONMENT', 'development'),
            'debug': django_settings.DEBUG,
        },
        'user': {
            'id': request.user.id,
            'username': request.user.username,
            'full_name': request.user.get_full_name(),
            'role': request.user.role,
            'permissions': {
                'is_admin': request.user.role == 'admin',
                'is_staff': request.user.is_staff,
                'is_superuser': request.user.is_superuser,
            }
        },
        'features': {
            'reports': True,
            'inventory_management': True,
            'sales_management': True,
            'user_management': request.user.role == 'admin',
            'system_settings': request.user.role == 'admin',
            'notifications': True,
        },
        'vendor': {'id': request.user.vendor.id, 'name': request.user.vendor.name, 'slug': request.user.vendor.slug} if request.user.vendor_id else None,
        'settings': settings_dict,
        'server_time': timezone.now(),
    }
    
    return Response({
        'success': True,
        'data': app_info
    })


@api_view(['GET'])
@permission_classes([permissions.IsAuthenticated])
def security_overview(request):
    """Get user security overview"""
    user = request.user
    
    # Get recent login history
    recent_sessions = UserSession.objects.filter(
        user=user
    ).order_by('-last_activity')[:10]
    
    # Get password history count
    password_changes = PasswordHistory.objects.filter(user=user).count()
    last_password_change = PasswordHistory.objects.filter(user=user).order_by('-created_at').first()
    
    security_data = {
        'two_factor_enabled': user.preferences.two_factor_enabled if hasattr(user, 'preferences') else False,
        'last_password_change': last_password_change.created_at if last_password_change else user.date_joined,
        'password_changes_count': password_changes,
        'active_sessions': UserSession.objects.filter(user=user, is_active=True).count(),
        'recent_sessions': UserSessionSerializer(recent_sessions, many=True, context={'request': request}).data,
        'login_notifications': user.preferences.login_notifications if hasattr(user, 'preferences') else True,
    }
    
    return Response({
        'success': True,
        'data': security_data
    })
