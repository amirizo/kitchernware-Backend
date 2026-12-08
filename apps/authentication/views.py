from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView
from rest_framework import status, permissions
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response
from django.contrib.auth.models import update_last_login
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from apps.vendors.serializers import ShopSignupSerializer
from .serializers import CustomTokenObtainPairSerializer, user_payload


class CustomTokenObtainPairView(TokenObtainPairView):
    serializer_class = CustomTokenObtainPairSerializer


@api_view(['POST'])
@permission_classes([permissions.IsAuthenticated])
def logout_view(request):
    return Response({'detail': 'Logout successful'}, status=status.HTTP_200_OK)


class SignupView(APIView):
    """
    Public: create a shop and its owner account, then sign the owner in.
    Rate-limited per IP (REST_FRAMEWORK DEFAULT_THROTTLE_RATES['signup']).
    """
    permission_classes = [permissions.AllowAny]
    authentication_classes = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'signup'

    def post(self, request):
        serializer = ShopSignupSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        vendor = serializer.save()
        owner = vendor.members.get()
        update_last_login(None, owner)
        refresh = CustomTokenObtainPairSerializer.get_token(owner)
        return Response(
            {'refresh': str(refresh), 'access': str(refresh.access_token), 'user': user_payload(owner)},
            status=status.HTTP_201_CREATED,
        )
