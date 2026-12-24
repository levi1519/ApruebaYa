from django.contrib import admin
from django.utils import timezone

from .models import Payment


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = [
        'get_student_name', 'get_student_email', 'get_student_province', 'get_student_city',
        'get_tutor_name', 'get_tutor_email', 'get_tutor_province', 'get_tutor_city',
        'amount', 'tutor_amount', 'status', 'paid_at', 'released_at',
        'commission_email_sent_at', 'commission_email_error',
    ]
    list_filter = [
        'status',
        'paid_at',
        'session__tutor__tutor_profile__province',
        'session__tutor__tutor_profile__city',
        'session__client__client_profile__province',
        'session__client__client_profile__city',
    ]
    search_fields = [
        'session__tutor__name', 'session__tutor__email',
        'session__client__name', 'session__client__email',
        'client_transaction_id'
    ]
    readonly_fields = [
        'paid_at', 'amount', 'tutor_amount', 'card_last_four', 'card_expiry', 'client_transaction_id',
        'commission_email_sent_at', 'commission_email_error', 'get_student_name', 'get_student_email',
        'get_student_province', 'get_student_city', 'get_tutor_name', 'get_tutor_email',
        'get_tutor_province', 'get_tutor_city', 'get_tutor_payout_account',
    ]
    actions = ['mark_as_released']
    ordering = ['-paid_at']

    fieldsets = (
        ('Cobro de tutor', {
            'fields': (
                'session', 'get_student_name', 'get_student_email', 'get_student_province', 'get_student_city',
                'amount', 'card_last_four', 'card_expiry', 'client_transaction_id', 'paid_at'
            )
        }),
        ('Pago de estudiantes', {
            'fields': (
                'status', 'get_tutor_name', 'get_tutor_email', 'get_tutor_province', 'get_tutor_city',
                'get_tutor_payout_account', 'tutor_amount', 'released_at', 'released_by',
                'commission_email_sent_at', 'commission_email_error'
            )
        }),
    )

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        return qs.select_related(
            'session',
            'session__tutor', 'session__client',
            'session__tutor__tutor_profile',
            'session__client__client_profile',
        )

    def get_student_name(self, obj):
        return obj.session.client.name
    get_student_name.short_description = 'Estudiante'

    def get_student_email(self, obj):
        return obj.session.client.email
    get_student_email.short_description = 'Email estudiante'

    def get_student_province(self, obj):
        return getattr(obj.session.client.client_profile, 'province', '') or '—'
    get_student_province.short_description = 'Provincia estudiante'

    def get_student_city(self, obj):
        return getattr(obj.session.client.client_profile, 'city', '') or '—'
    get_student_city.short_description = 'Ciudad estudiante'

    def get_tutor_name(self, obj):
        return obj.session.tutor.name
    get_tutor_name.short_description = 'Tutor'

    def get_tutor_email(self, obj):
        return obj.session.tutor.email
    get_tutor_email.short_description = 'Email tutor'

    def get_tutor_province(self, obj):
        return getattr(obj.session.tutor.tutor_profile, 'province', '') or '—'
    get_tutor_province.short_description = 'Provincia tutor'

    def get_tutor_city(self, obj):
        return getattr(obj.session.tutor.tutor_profile, 'city', '') or '—'
    get_tutor_city.short_description = 'Ciudad tutor'

    def get_tutor_payout_account(self, obj):
        # The account number is never shown in full (see TutorProfile help_text)
        number = getattr(obj.session.tutor.tutor_profile, 'payout_account_number', '') or ''
        return f'**** **** {number[-4:]}' if number else '—'
    get_tutor_payout_account.short_description = 'Cuenta de cobro del tutor'

    def mark_as_released(self, request, queryset):
        pending = queryset.filter(status='paid')
        updated = pending.update(
            status='released',
            released_at=timezone.now(),
            released_by=request.user
        )
        self.message_user(request, f'{updated} pago(s) marcados como liberados.')
    mark_as_released.short_description = 'Liberar manualmente (fallback — normalmente esto ocurre automáticamente)'
