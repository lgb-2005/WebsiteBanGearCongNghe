import logging

from django import forms
from django.contrib.auth.forms import SetPasswordForm
from django.db import transaction
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods

from . import password_reset as recovery
from .models import PasswordResetChallenge, User

logger = logging.getLogger(__name__)


class RecoveryEmailForm(forms.Form):
    email = forms.EmailField(
        max_length=254, label='Email tài khoản',
        error_messages={'required': 'Vui lòng nhập email.', 'invalid': 'Vui lòng nhập địa chỉ email hợp lệ.'},
        widget=forms.EmailInput(attrs={
            'class': 'form-input', 'autocomplete': 'email', 'placeholder': 'Email của bạn', 'autofocus': True,
        }),
    )


def get_challenge(request):
    challenge_id = request.session.get(recovery.SESSION_KEY)
    if not challenge_id:
        return None
    return PasswordResetChallenge.objects.select_related('user').filter(pk=challenge_id).first()


@sensitive_post_parameters('otp', 'new_password1', 'new_password2')
@never_cache
@require_http_methods(['GET', 'POST'])
def forgot_password(request):
    challenge = get_challenge(request)
    stage = 'email'
    if request.session.get(recovery.SESSION_KEY):
        stage = 'otp'
    if challenge and recovery.valid_challenge(challenge, challenge.user) and challenge.verified_at:
        stage = 'reset'
    if request.GET.get('step') == 'email':
        stage = 'email'
    email_form = RecoveryEmailForm()
    password_form = None
    message = ''
    error = ''
    status = 200
    retry_after = 0

    if request.method == 'POST':
        action = request.POST.get('action')
        if action in ('send', 'resend'):
            # An email submission must keep its own form on failure, even when
            # this browser still has a challenge for a previous email.
            if action == 'send':
                stage = 'email'
            data = request.POST if action == 'send' else {'email': request.session.get(recovery.EMAIL_SESSION_KEY, '')}
            email_form = RecoveryEmailForm(data)
            if email_form.is_valid():
                email = email_form.cleaned_data['email']
                retry_after = recovery.reserve_send(email, request.META.get('REMOTE_ADDR', 'unknown'))
                if retry_after:
                    error = f'Vui lòng chờ {retry_after} giây trước khi yêu cầu mã mới.'
                    status = 429
                else:
                    try:
                        challenge_id = recovery.send_otp(email)
                    except Exception:
                        # Do not log OTP, email credentials, or exception payloads.
                        logger.error('Password reset email delivery failed')
                        error = 'Chưa thể gửi email lúc này. Vui lòng thử lại sau.'
                        status = 503
                    else:
                        request.session[recovery.SESSION_KEY] = challenge_id
                        request.session[recovery.EMAIL_SESSION_KEY] = email
                        return redirect(reverse('accounts:forgot_password') + '?sent=1')
            else:
                stage, status = 'email', 400
        elif action == 'verify':
            challenge_id = request.session.get(recovery.SESSION_KEY)
            if challenge_id and recovery.verify_otp(challenge_id, request.POST.get('otp', '').strip()):
                return redirect('accounts:forgot_password')
            error, status = recovery.INVALID_MESSAGE, 400
        elif action == 'reset':
            # Lock the user first, as sending and verification do, to serialize reuse.
            with transaction.atomic():
                user = User.objects.select_for_update().filter(pk=challenge.user_id).first() if challenge else None
                locked = PasswordResetChallenge.objects.select_for_update().filter(pk=challenge.pk).first() if challenge else None
                if not user or not recovery.valid_challenge(locked, user) or not locked.verified_at:
                    error = 'Phiên đặt lại mật khẩu đã hết hạn. Vui lòng yêu cầu mã OTP mới.'
                    stage, status = 'email', 400
                else:
                    password_form = SetPasswordForm(user, request.POST)
                    if password_form.is_valid():
                        password_form.save()
                        locked.delete()
                        request.session.pop(recovery.SESSION_KEY, None)
                        request.session.pop(recovery.EMAIL_SESSION_KEY, None)
                        request.session.cycle_key()
                        done_url = reverse('accounts:password_reset_done')
                        if user.is_staff or user.is_superuser:
                            done_url += '?admin=1'
                        return redirect(done_url)
                    stage, status = 'reset', 400
        else:
            error, status = 'Yêu cầu không hợp lệ.', 400

    if request.GET.get('sent') and stage == 'otp':
        message = recovery.SEND_MESSAGE
    if stage == 'reset' and password_form is None:
        password_form = SetPasswordForm(challenge.user)
    if password_form:
        for field in password_form.fields.values():
            field.widget.attrs.update({'class': 'form-input', 'autocomplete': 'new-password'})
    response = render(request, 'accounts/forgot_password.html', {
        'stage': stage, 'email_form': email_form, 'password_form': password_form,
        'recovery_email': request.session.get(recovery.EMAIL_SESSION_KEY, ''),
        'message': message, 'error': error,
    }, status=status)
    if retry_after:
        response['Retry-After'] = str(retry_after)
    return response


@never_cache
@require_http_methods(['GET'])
def password_reset_done(request):
    login_route = 'core:admin_login' if request.GET.get('admin') == '1' else 'accounts:login'
    return render(request, 'accounts/password_reset_done.html', {'login_url': reverse(login_route)})
