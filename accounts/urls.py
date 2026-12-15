from django.urls import path
from . import views
from . import password_reset_views

app_name = 'accounts'

urlpatterns = [
    path('quen-mat-khau/', password_reset_views.forgot_password, name='forgot_password'),
    path('quen-mat-khau/hoan-tat/', password_reset_views.password_reset_done, name='password_reset_done'),
    path('dang-ky/', views.register, name='register'),
    path('dang-nhap/', views.login_view, name='login'),
    path('dang-xuat/', views.logout_view, name='logout'),
    path('profile/', views.profile, name='profile'),
    path('profile/edit/', views.profile_edit, name='profile_edit'),
    path('profile/update/', views.update_profile, name='update_profile'),
    path('profile/change-password/', views.change_password, name='change_password'),
]
