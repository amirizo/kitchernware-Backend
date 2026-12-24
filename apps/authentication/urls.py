from django.urls import path

from . import views

urlpatterns = [
    path('login/', views.CustomTokenObtainPairView.as_view(), name='token_obtain_pair'),
    path('login/code/', views.SignInCodeView.as_view(), name='sign-in-code'),
    path('login/resend/', views.ResendSignInCodeView.as_view(), name='resend-sign-in-code'),
    path('refresh/', views.SessionRefreshView.as_view(), name='token_refresh'),
    path('logout/', views.logout_view, name='logout'),
    path('signup/', views.SignupView.as_view(), name='signup'),
    path('password/forgot/', views.ForgotPasswordView.as_view(), name='forgot-password'),
    path('password/reset/', views.ResetPasswordView.as_view(), name='reset-password'),
    path('two-factor/start/', views.two_factor_start, name='two-factor-start'),
    path('two-factor/on/', views.two_factor_on, name='two-factor-on'),
    path('two-factor/off/', views.two_factor_off, name='two-factor-off'),
]
