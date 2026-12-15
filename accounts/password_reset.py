"""Email OTP recovery. All limits and grants are persisted across workers."""
from datetime import timedelta
import hashlib
import secrets
import uuid

from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone

from .models import PasswordResetChallenge, PasswordResetThrottle, User

OTP_LIFETIME = 600
RESET_LIFETIME = 300
MAX_ATTEMPTS = 5
RESEND_SECONDS = 60
SESSION_KEY = 'password_reset_challenge'
EMAIL_SESSION_KEY = 'password_reset_email'
SEND_MESSAGE = 'Nếu email thuộc tài khoản đang hoạt động, mã OTP đã được gửi. Vui lòng kiểm tra hộp thư và thư rác.'
INVALID_MESSAGE = 'Mã OTP không hợp lệ hoặc đã hết hạn. Vui lòng yêu cầu mã mới.'


def reserve_send(email, ip):
    """Return retry seconds, or reserve one send (5/email/hour, 20/IP/hour)."""
    now = timezone.now()
    entries = [('email:' + email.casefold(), 5, RESEND_SECONDS), ('ip:' + ip, 20, 0)]
    with transaction.atomic():
        rows = []
        retry = 0
        for value, maximum, cooldown in entries:
            key = hashlib.sha256(value.encode()).hexdigest()
            row, _ = PasswordResetThrottle.objects.get_or_create(
                key=key,
                defaults={'window_start': now, 'last_sent_at': now - timedelta(hours=1)},
            )
            row = PasswordResetThrottle.objects.select_for_update().get(pk=row.pk)
            if now >= row.window_start + timedelta(hours=1):
                row.window_start, row.count = now, 0
            remaining = (row.last_sent_at + timedelta(seconds=cooldown) - now).total_seconds()
            if row.count >= maximum:
                remaining = max(remaining, (row.window_start + timedelta(hours=1) - now).total_seconds())
            retry = max(retry, int(remaining + 0.999))
            rows.append(row)
        if retry > 0:
            return retry
        for row in rows:
            row.count += 1
            row.last_sent_at = now
            row.save()
    return 0


def send_otp(email):
    # A random, nonexistent challenge keeps the response the same for unknown emails.
    challenge_id = uuid.uuid4()
    with transaction.atomic():
        users = list(User.objects.select_for_update().filter(email__iexact=email, is_active=True)[:2])
        if len(users) != 1 or not users[0].has_usable_password():
            return str(challenge_id)
        user = users[0]
        otp = f'{secrets.randbelow(1_000_000):06d}'
        PasswordResetChallenge.objects.filter(user=user).delete()
        PasswordResetChallenge.objects.create(
            id=challenge_id, user=user, email=user.email,
            otp_hash=make_password(otp), password_hash=user.password,
            expires_at=timezone.now() + timedelta(seconds=OTP_LIFETIME),
        )
        sent = send_mail(
            'TechGear - Mã OTP đặt lại mật khẩu',
            f'Mã OTP đặt lại mật khẩu của bạn là: {otp}\n\n'
            'Mã có hiệu lực trong 10 phút và chỉ được sử dụng một lần. '
            'Không chia sẻ mã này với bất kỳ ai.\n'
            'Nếu bạn không yêu cầu đặt lại mật khẩu, hãy bỏ qua email này.',
            settings.DEFAULT_FROM_EMAIL, [user.email], fail_silently=False,
        )
        if sent != 1:
            raise RuntimeError('OTP email was not accepted by the email backend')
    return str(challenge_id)


def valid_challenge(challenge, user):
    return bool(
        challenge and user.is_active and user.has_usable_password()
        and challenge.expires_at > timezone.now()
        and challenge.attempts < MAX_ATTEMPTS
        and challenge.password_hash == user.password
        and challenge.email == user.email
    )


def verify_otp(challenge_id, otp):
    user_id = PasswordResetChallenge.objects.filter(pk=challenge_id).values_list('user_id', flat=True).first()
    if user_id is None:
        return False
    with transaction.atomic():
        user = User.objects.select_for_update().filter(pk=user_id).first()
        challenge = PasswordResetChallenge.objects.select_for_update().filter(pk=challenge_id).first()
        if not user or not valid_challenge(challenge, user) or challenge.verified_at:
            return False
        # Every submitted value consumes an attempt, including malformed values.
        challenge.attempts += 1
        valid = len(otp) == 6 and otp.isascii() and otp.isdigit() and check_password(otp, challenge.otp_hash)
        if valid:
            challenge.verified_at = timezone.now()
            challenge.expires_at = challenge.verified_at + timedelta(seconds=RESET_LIFETIME)
            challenge.otp_hash = ''
            # A correct fifth attempt is allowed; failed fifth attempts stay locked.
            challenge.attempts = 0
        challenge.save()
        return valid
