from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import viewsets, permissions, status
from rest_framework.decorators import action
from rest_framework.response import Response
from .insights import member_insights
from .models import User
from .security import password_changed, set_new_password
from .serializers import UserSerializer, UserDetailSerializer, UserCreateUpdateSerializer, OwnProfileSerializer
from apps.core.permissions import IsAdminUser
from apps.core.tenancy import VendorScopedMixin


class UserViewSet(VendorScopedMixin, viewsets.ModelViewSet):
    """A shop's team. Administrators see and manage only their own shop's members."""
    queryset = User.objects.select_related('vendor')
    permission_classes = [permissions.IsAuthenticated]
    filterset_fields = ['role', 'is_active']
    search_fields = ['first_name', 'last_name', 'username', 'email', 'phone', 'employee_id']
    ordering_fields = ['date_joined', 'first_name', 'last_name', 'email']

    def get_serializer_class(self):
        if self.action in ['create', 'update', 'partial_update']:
            return UserCreateUpdateSerializer
        elif self.action == 'retrieve':
            return UserDetailSerializer
        return UserSerializer

    def get_permissions(self):
        # Editing someone else's account (role, pay, status) is for shop administrators only;
        # people edit themselves through update_profile
        if self.action in ['create', 'destroy', 'list', 'retrieve', 'insights', 'update', 'partial_update', 'sellers',
                           'reset_password']:
            permission_classes = [IsAdminUser]
        else:
            permission_classes = [permissions.IsAuthenticated]
        return [permission() for permission in permission_classes]

    @action(detail=False, methods=['get'])
    def me(self, request):
        serializer = UserDetailSerializer(request.user)
        return Response(serializer.data)

    @action(detail=False, methods=['put'])
    def update_profile(self, request):
        serializer = OwnProfileSerializer(request.user, data=request.data, partial=True)
        if serializer.is_valid():
            serializer.save()
            return Response(UserDetailSerializer(request.user).data)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    @action(detail=False, methods=['post'])
    def change_password(self, request):
        user = request.user
        old_password = request.data.get('old_password')
        new_password = request.data.get('new_password')

        if not user.check_password(old_password):
            return Response({'detail': 'Old password is incorrect'}, status=status.HTTP_400_BAD_REQUEST)

        user.set_password(new_password)
        user.save()
        password_changed(user)
        return Response({'detail': 'Password changed successfully'})

    @action(detail=True, methods=['post'])
    def reset_password(self, request, pk=None):
        """A shop administrator sets a new password for a member of their own shop (e.g. one who
        forgot theirs). Their own password is changed from the profile, which asks for the old one."""
        member = self.get_object()  # only members of the admin's own shop are found
        if member.pk == request.user.pk:
            return Response({'detail': 'Change your own password from your profile.'},
                            status=status.HTTP_400_BAD_REQUEST)
        new_password = request.data.get('new_password') or ''
        try:
            validate_password(new_password, user=member)
        except DjangoValidationError as e:
            return Response({'new_password': list(e.messages)}, status=status.HTTP_400_BAD_REQUEST)
        set_new_password(member, new_password, by_admin=True)
        return Response({'detail': 'Password reset.'})

    @action(detail=False, methods=['get'])
    def sellers(self, request):
        sellers = self.get_queryset().filter(role='seller')
        serializer = UserDetailSerializer(sellers, many=True)
        return Response(serializer.data)

    @action(detail=True, methods=['get'])
    def insights(self, request, pk=None):
        """Admin view of one team member: sales totals, 30-day trend, best sellers and recent sales."""
        return Response(member_insights(self.get_object()))
