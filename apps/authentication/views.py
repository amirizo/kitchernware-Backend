import logging

from django.contrib.auth.password_validation import validate_password
from django.core import signing
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import permissions, status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import APIException, Throttled, ValidationError
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from apps.users.models import EmailCode, User
from apps.users.security import TooManyCodes, check_code, notify, send_code, set_new_password, use_code
from apps.vendors.serializers import ShopSignupSerializer

from .serializers import (
    CustomTokenObtainPairSerializer, SessionRefreshSerializer, check_may_sign_in, start_session,
)

logger = logging.getLogger(__name__)

# How long someone who gave the right password has to finish with a code
CHALLENGE_AGE = 15 * 60
WRONG_CODE = 'That code is wrong or has expired. Check the email, or ask for a new one.'


class NotSent(APIException):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    default_detail = "We couldn't send the email. Try again in a minute."


def email_code(user, purpose):
    try:
        send_code(user, purpose)
    except TooManyCodes:
        raise Throttled(detail='Too many codes were sent. Try again in an hour.')
    except Exception:
        logger.exception('Code for user %s was not sent', user.pk)
        raise NotSent()


def masked(email):
    """a***n@example.com: enough to know which mailbox to open"""
    name, _, domain = email.partition('@')
    return f'{name[0]}***{name[-1] if len(name) > 2 else ""}@{domain}'


class PublicView(APIView):
    permission_classes = [permissions.AllowAny]
    authentication_classes = []
    throttle_classes = [ScopedRateThrottle]


class CustomTokenObtainPairView(TokenObtainPairView):
    """Email and password. Signs in, or with two-factor on sends a code and answers with a challenge."""
    serializer_class = CustomTokenObtainPairSerializer

    def post(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.validated_data['user']
        if not user.two_factor:
            return Response(start_session(user))
        email_code(user, EmailCode.SIGN_IN)
        return Response({'two_factor': True, 'challenge': make_challenge(user), 'sent_to': masked(user.email)})


def make_challenge(user):
    # Ends when the password changes, like everything else that rests on it
    return signing.dumps({'user': user.pk, 'password': user.password[-12:]}, salt='sign-in')


def challenged_user(request):
    try:
        data = signing.loads(str(request.data.get('challenge') or ''), salt='sign-in', max_age=CHALLENGE_AGE)
    except signing.BadSignature:
        data = {}
    user = User.objects.filter(pk=data.get('user'), is_active=True).first()
    if not user or user.password[-12:] != data['password']:
        raise ValidationError({'detail': 'This took too long. Sign in with your password again.'})
    check_may_sign_in(user)
    return user


class SignInCodeView(PublicView):
    throttle_scope = 'check_code'

    def post(self, request):
        user = challenged_user(request)
        code = check_code(user, EmailCode.SIGN_IN, request.data.get('code'))
        if not code or not use_code(code):
            raise ValidationError({'detail': WRONG_CODE})
        return Response(start_session(user))


class ResendSignInCodeView(PublicView):
    throttle_scope = 'send_code'

    def post(self, request):
        email_code(challenged_user(request), EmailCode.SIGN_IN)
        return Response({'detail': 'Sent.'})


def account(email):
    email = str(email or '').strip()
    found = list(User.objects.filter(email__iexact=email, is_active=True)[:2])
    # Two accounts that differ only in capitals: then the capitals count
    return found[0] if len(found) == 1 else next((u for u in found if u.email == email), None)


class ForgotPasswordView(PublicView):
    """Always answers the same, so it can't be used to find out who has an account."""
    throttle_scope = 'send_code'

    def post(self, request):
        user = account(request.data.get('email'))
        if user:
            try:
                send_code(user, EmailCode.RESET, wait=False)
            except TooManyCodes:
                logger.warning('Too many reset codes for user %s', user.pk)
        return Response({'detail': 'If that email has an account, a code is on its way.'})


class ResetPasswordView(PublicView):
    throttle_scope = 'check_code'

    def post(self, request):
        password = str(request.data.get('new_password') or '')
        # Before the code, so a weak password doesn't cost a try
        check_password_rules(password)
        user = account(request.data.get('email'))
        code = check_code(user, EmailCode.RESET, request.data.get('code')) if user else None
        if not code:
            raise ValidationError({'code': [WRONG_CODE]})
        check_password_rules(password, user)
        if not use_code(code):
            raise ValidationError({'code': [WRONG_CODE]})
        set_new_password(user, password)
        return Response({'detail': 'Password changed.'})


def check_password_rules(password, user=None):
    try:
        validate_password(password, user)
    except DjangoValidationError as exc:
        raise ValidationError({'new_password': list(exc.messages)})


class SessionRefreshView(TokenRefreshView):
    serializer_class = SessionRefreshSerializer


@api_view(['POST'])
@permission_classes([permissions.IsAuthenticated])
def two_factor_start(request):
    """Send a code first, to be sure the mailbox works before signing in depends on it."""
    email_code(request.user, EmailCode.TWO_FACTOR)
    return Response({'sent_to': request.user.email})


@api_view(['POST'])
@permission_classes([permissions.IsAuthenticated])
def two_factor_on(request):
    user = request.user
    code = check_code(user, EmailCode.TWO_FACTOR, request.data.get('code'))
    if not code or not use_code(code):
        raise ValidationError({'detail': WRONG_CODE})
    user.two_factor = True
    user.save(update_fields=['two_factor'])
    notify(user, 'Two-factor sign-in is on', 'From now on, signing in also asks for a code sent to this email.')
    return Response({'two_factor': True})


@api_view(['POST'])
@permission_classes([permissions.IsAuthenticated])
def two_factor_off(request):
    user = request.user
    if not user.check_password(str(request.data.get('password') or '')):
        raise ValidationError({'detail': 'That password is wrong.'})
    if user.two_factor:
        user.two_factor = False
        user.save(update_fields=['two_factor'])
        notify(user, 'Two-factor sign-in is off', 'Signing in now only asks for your password.')
    return Response({'two_factor': False})


@api_view(['POST'])
@permission_classes([permissions.IsAuthenticated])
def logout_view(request):
    return Response({'detail': 'Logout successful'}, status=status.HTTP_200_OK)


class SignupView(PublicView):
    """
    Public: create a shop and its owner account, then sign the owner in.
    Rate-limited per IP (REST_FRAMEWORK DEFAULT_THROTTLE_RATES['signup']).
    """
    throttle_scope = 'signup'

    def post(self, request):
        serializer = ShopSignupSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response(start_session(serializer.save().members.get()), status=status.HTTP_201_CREATED)
