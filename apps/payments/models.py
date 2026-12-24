from decimal import Decimal
from django.db import models
from django.conf import settings


class Payment(models.Model):
    """
    Payment record for a session: simulated charge to the student
    (no real money moves) and settlement of the tutor's share.
    """

    STATUS_CHOICES = (
        ('paid', 'Paid (held by platform)'),
        ('released', 'Released to tutor'),
        ('failed', 'Payment failed'),
    )

    session = models.OneToOneField('academicTutoring.ClassSession', on_delete=models.CASCADE, related_name='payment', verbose_name='Session')

    # --- Simulated charge to the student ---
    amount = models.DecimalField(max_digits=6, decimal_places=2, verbose_name='Amount charged (class price)')
    card_last_four = models.CharField(max_length=4, blank=True, null=True, verbose_name='Card last 4 digits',
        help_text='Last 4 digits only — full card number is never stored.'
    )
    card_expiry = models.CharField(max_length=5, blank=True, null=True, verbose_name='Card expiry (MM/YY)',
        help_text='Stored as entered, e.g. "08/27". CVC is never stored.'
    )
    client_transaction_id = models.CharField(max_length=50, blank=True, null=True, verbose_name='Internal transaction reference',
        help_text='Always prefixed "SIMULATED-" followed by the session pk.'
    )
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='paid', verbose_name='Estado del pago')
    paid_at = models.DateTimeField(auto_now_add=True, verbose_name='Fecha de cobro')

    # --- Liberación al tutor (transferencia manual) ---
    tutor_amount = models.DecimalField(max_digits=6, decimal_places=2, verbose_name='Monto correspondiente al tutor (50%)')
    released_at = models.DateTimeField(null=True, blank=True, verbose_name='Fecha de liberación al tutor')
    released_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='payments_released', verbose_name='Liberado por (admin)')

    # --- Email delivery audit trail ---
    commission_email_sent_at = models.DateTimeField(null=True, blank=True, verbose_name='Correo de acreditación enviado el')
    commission_email_error = models.TextField(blank=True, default='', verbose_name='Error de envío de correo')

    class Meta:
        verbose_name = 'Pago'
        verbose_name_plural = 'Pagos'
        ordering = ['-paid_at']

    def __str__(self):
        return f"Pago sesión #{self.session_id} — ${self.amount} ({self.get_status_display()})"

    def save(self, *args, **kwargs):
        if not self.tutor_amount:
            self.tutor_amount = round(self.amount * Decimal('0.5'), 2)
        super().save(*args, **kwargs)
