import logging

from django.core.mail import send_mail
from django.template.loader import render_to_string
from django.utils import timezone

from apps.accounts.models import Notification

logger = logging.getLogger(__name__)


def send_commission_credited_email(session):
    """
    Best-effort notification to the tutor that their commission
    has been automatically credited to their payout bank account.
    """
    tutor = session.tutor
    payment = session.payment
    profile = tutor.tutor_profile
    subject_ref = session.subject_ref

    account_type_display = profile.get_payout_account_type_display() if profile.payout_account_type else "Bancaria"
    masked_account = (
        f"**** **** {profile.payout_account_last_four}"
        if profile.payout_account_last_four
        else "N/A"
    )

    context = {
        "tutor_name": tutor.name,
        "session_subject": subject_ref.name if subject_ref else "Sin materia",
        "amount": str(payment.tutor_amount),
        "masked_account": masked_account,
        "account_type": account_type_display,
        "account_holder": profile.payout_account_holder_name or "",
        "bank_name": profile.payout_account_bank_name or "",
        "session_date": session.scheduled_date,
    }

    try:
        html_message = render_to_string("emails/commission_credited.html", context)
        plain_message = render_to_string("emails/commission_credited.txt", context)
        send_mail(
            subject="[ApruebaYA] Tu comisión ha sido acreditada",
            message=plain_message,
            from_email=None,
            recipient_list=[tutor.email],
            html_message=html_message,
            fail_silently=False,
        )
        payment.commission_email_sent_at = timezone.now()
        payment.commission_email_error = ''
        payment.save(update_fields=['commission_email_sent_at', 'commission_email_error'])
    except Exception as exc:
        logger.exception(
            "Failed to send commission credited email for session %s to tutor %s",
            session.id, tutor.id
        )
        payment.commission_email_error = str(exc)
        payment.save(update_fields=['commission_email_error'])

    try:
        Notification.objects.create(
            recipient=tutor,
            message=(
                f'💰 Comisión de ${payment.tutor_amount} acreditada '
                f'por "{subject_ref.name if subject_ref else "Sin materia"}". '
                f'Destino: Cuenta {account_type_display} {masked_account}.'
            ),
        )
    except Exception:
        logger.exception(
            "Failed to create commission notification for session %s",
            session.id
        )
