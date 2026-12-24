import re as _re
import unicodedata
import logging
import io
from datetime import datetime, timedelta

from django.conf import settings
from django.core.validators import MinValueValidator, MaxValueValidator, MaxLengthValidator
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.db.models import Q, Index, CheckConstraint, UniqueConstraint
from django.db.models.signals import pre_delete
from django.dispatch import receiver
from django.utils import timezone

from apps.accounts.models import TutorProfile
from apps.payments.emails import send_commission_credited_email

logger = logging.getLogger(__name__)


class Report(models.Model):
    """
    Reporte entre un estudiante y un tutor por una falta grave;
    reporter_role indica quien lo presento.
    Anonimo para la parte reportada — solo el admin tiene acceso completo.
    No se vincula a una sesion especifica (decision de simplicidad);
    el texto libre debe incluir hora aproximada para que el admin
    cruce manualmente con el video de la sesion correspondiente.
    """

    STUDENT_REPORT_REASON_CHOICES = (
        ('no_show', 'El tutor no se presento a la sesion'),
        ('inappropriate_conduct', 'Conducta inapropiada durante la sesion'),
        ('poor_quality', 'Calidad de ensenanza muy por debajo de lo esperado'),
        ('safety_concern', 'Preocupacion de seguridad o trato indebido'),
    )

    TUTOR_REPORT_REASON_CHOICES = (
        ('no_show', 'El estudiante no se presento a la sesion'),
        ('abusive_behavior', 'Comportamiento abusivo o irrespetuoso'),
        ('inappropriate_content', 'Contenido inapropiado compartido durante la sesion'),
        ('other', 'Otro motivo (especificar en el texto)'),
    )

    REASON_CHOICES = STUDENT_REPORT_REASON_CHOICES + TUTOR_REPORT_REASON_CHOICES

    REPORTER_ROLE_CHOICES = (
        ('student', 'Estudiante'),
        ('tutor', 'Tutor'),
    )

    STATUS_CHOICES = (
        ('pending', 'Pendiente de revision'),
        ('no_action', 'Revisado — sin accion'),
        ('banned', 'Revisado — usuario baneado'),
    )

    reporter_role = models.CharField(
        max_length=10,
        choices=REPORTER_ROLE_CHOICES,
        default='student',
        verbose_name='Rol de quien reporta'
    )

    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='reports_filed',
        limit_choices_to={'user_type': 'client'},
        verbose_name='Estudiante que reporta'
    )
    tutor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='reports_received',
        limit_choices_to={'user_type': 'tutor'},
        verbose_name='Tutor reportado'
    )
    reason = models.CharField(
        max_length=30,
        choices=REASON_CHOICES,
        verbose_name='Motivo'
    )
    details = models.TextField(
        verbose_name='Detalles',
        help_text='Describe que ocurrio y la hora aproximada de la sesion, para poder verificar contra el video.'
    )
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default='pending',
        verbose_name='Estado'
    )
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='Fecha de creación')
    reviewed_at = models.DateTimeField(null=True, blank=True, verbose_name='Fecha de revision')
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL, null=True, blank=True,
        related_name='reports_reviewed',
        verbose_name='Revisado por (admin)'
    )

    session = models.ForeignKey(
        'academicTutoring.ClassSession',
        on_delete=models.CASCADE,
        related_name='reports',
        null=True,
        blank=True,
        verbose_name='Sesión de clase'
    )

    class Meta:
        verbose_name = 'Reporte'
        verbose_name_plural = 'Reportes'
        ordering = ['-created_at']
        constraints = [
            UniqueConstraint(
                fields=['session', 'reporter_role'],
                condition=Q(session__isnull=False),
                name='one_report_per_session_per_role',
                violation_error_message='Ya existe un reporte para esta sesion.',
            ),
        ]

    def clean(self):
        super().clean()
        if not self.student_id or not self.tutor_id:
            raise ValidationError('El reporte debe incluir estudiante y tutor.')

    def get_reporter(self):
        return self.student if self.reporter_role == 'student' else self.tutor

    def get_reported_party(self):
        return self.tutor if self.reporter_role == 'student' else self.student

    def __str__(self):
        reporter = self.get_reporter()
        reported = self.get_reported_party()
        return f"Reporte de {reporter.name} sobre {reported.name} ({self.get_status_display()})"


def sanitize_s3_filename(instance, filename):
    """
    Sanitize filename for Supabase S3 compatibility.
    Removes accents, replaces spaces with underscores, strips non-ASCII.
    """
    normalized = unicodedata.normalize('NFKD', filename)
    ascii_name = normalized.encode('ascii', 'ignore').decode('ascii')
    safe_name = _re.sub(r'[^A-Za-z0-9._-]', '_', ascii_name)
    safe_name = _re.sub(r'_+', '_', safe_name).strip('_')
    return f'sessions/materials/{safe_name}'


class ClassSessionManager(models.Manager):
    """
    Custom manager for ClassSession model.
    Provides optimized queries for tutor and client sessions.
    """

    def get_tutor_sessions(self, tutor, status=None):
        """
        Get sessions for a specific tutor with optimized queries.

        Args:
            tutor: User instance (must be tutor)
            status: Optional status filter

        Returns:
            QuerySet: Sessions with select_related optimization
        """
        qs = self.get_queryset().select_related(
            'tutor', 'client',
            'tutor__tutor_profile',
            'client__client_profile'
        ).filter(tutor=tutor)

        if status:
            qs = qs.filter(status=status)

        return qs.order_by('scheduled_date', 'scheduled_time')

    def get_client_sessions(self, client, status=None):
        """
        Get sessions for a specific client with optimized queries.

        Args:
            client: User instance (must be client)
            status: Optional status filter

        Returns:
            QuerySet: Sessions with select_related optimization
        """
        qs = self.get_queryset().select_related(
            'tutor', 'client',
            'tutor__tutor_profile',
            'client__client_profile'
        ).filter(client=client)

        if status:
            qs = qs.filter(status=status)

        return qs.order_by('scheduled_date', 'scheduled_time')


class AvailabilityBlock(models.Model):
    """
    A 14-day availability window created by a tutor.
    Only one active block per tutor at a time.
    Cannot be deleted once created.
    A new block can only be created after the current one expires.
    """
    tutor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='availability_blocks',
        limit_choices_to={'user_type': 'tutor'},
        verbose_name='Tutor',
    )
    start_date = models.DateField(verbose_name='Fecha de inicio')
    end_date = models.DateField(verbose_name='Fecha de fin (inicio + 13 días)')
    is_active = models.BooleanField(
        default=True,
        verbose_name='Activo',
    )
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='Fecha de creación')

    class Meta:
        verbose_name = 'Bloque de disponibilidad'
        verbose_name_plural = 'Bloques de disponibilidad'
        ordering = ['-start_date']

    def __str__(self):
        return f"{self.tutor.name} — {self.start_date} → {self.end_date}"

    @property
    def slot_count(self):
        return self.slots.count()

    @property
    def is_published(self):
        """True if the block has at least 3 slots and is therefore visible to students."""
        return self.slot_count >= 3

    def save(self, *args, **kwargs):
        if not self.pk:
            self.end_date = self.start_date + timedelta(days=13)
        super().save(*args, **kwargs)

    def clean(self):
        today = timezone.localdate()
        if self.start_date and self.start_date < today:
            raise ValidationError({'start_date': 'El bloque debe comenzar hoy o en una fecha futura.'})
        if not self.pk:
            existing = AvailabilityBlock.objects.filter(
                tutor=self.tutor,
                end_date__gte=today,
            ).exists()
            if existing:
                raise ValidationError(
                    'Ya tienes un bloque de disponibilidad activo. '
                    'Podrás crear uno nuevo cuando el bloque actual expire.'
                )


class AvailabilitySlot(models.Model):
    """
    A specific date + time slot within an AvailabilityBlock.
    Duration is always 2 hours (120 minutes), calculated automatically.
    Students can book this slot for a ClassSession.
    """
    block = models.ForeignKey(
        AvailabilityBlock,
        on_delete=models.CASCADE,
        related_name='slots',
        verbose_name='Bloque',
    )
    slot_date = models.DateField(verbose_name='Fecha del slot')
    start_time = models.TimeField(verbose_name='Hora de inicio')
    end_time = models.TimeField(verbose_name='Hora de fin (inicio + 2h)')
    crosses_midnight = models.BooleanField(default=False)
    is_booked = models.BooleanField(
        default=False,
        verbose_name='Reservado',
        help_text='True when a confirmed ClassSession occupies this slot.',
    )
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='Fecha de creación')

    class Meta:
        verbose_name = 'Slot de disponibilidad'
        verbose_name_plural = 'Slots de disponibilidad'
        ordering = ['slot_date', 'start_time']
        constraints = [
            CheckConstraint(
                condition=(
                    Q(end_time__gt=models.F('start_time'), crosses_midnight=False) |
                    Q(end_time__lte=models.F('start_time'), crosses_midnight=True)
                ),
                name='chk_avslot_end_after_start_or_crosses_midnight',
            ),
        ]

    def __str__(self):
        return f"{self.slot_date} {self.start_time.strftime('%H:%M')}–{self.end_time.strftime('%H:%M')}"

    @property
    def duration_minutes(self):
        dt_start = datetime.combine(self.slot_date, self.start_time)
        dt_end = datetime.combine(self.slot_date, self.end_time)
        if self.crosses_midnight:
            dt_end += timedelta(days=1)
        return int((dt_end - dt_start).total_seconds() // 60)

    def save(self, *args, **kwargs):
        if not self.pk:
            dt_start = datetime.combine(self.slot_date, self.start_time)
            dt_end = dt_start + timedelta(hours=2)
            self.end_time = dt_end.time()
            self.crosses_midnight = self.end_time <= self.start_time
        super().save(*args, **kwargs)

    def clean(self):
        if self.slot_date and self.block_id:
            block = self.block
            if not (block.start_date <= self.slot_date <= block.end_date):
                raise ValidationError(
                    f'La fecha del slot debe estar dentro del bloque '
                    f'({block.start_date} → {block.end_date}).'
                )

        if self.slot_date and self.start_time and self.block_id:
            dt_start = datetime.combine(self.slot_date, self.start_time)
            dt_end = dt_start + timedelta(hours=2)
            end_time = dt_end.time()
            crosses = end_time <= self.start_time

            def to_minutes(start_t, end_t, crosses_m):
                s = start_t.hour * 60 + start_t.minute
                e = end_t.hour * 60 + end_t.minute
                if crosses_m:
                    e += 24 * 60
                return s, e

            self_start_min, self_end_min = to_minutes(self.start_time, end_time, crosses)

            other_slots = AvailabilitySlot.objects.filter(
                block=self.block_id,
                slot_date=self.slot_date,
            )
            if self.pk:
                other_slots = other_slots.exclude(pk=self.pk)

            for other in other_slots:
                o_start, o_end = to_minutes(other.start_time, other.end_time, other.crosses_midnight)
                if self_start_min < o_end and o_start < self_end_min:
                    raise ValidationError(
                        f'Este horario se solapa con otro slot del mismo día '
                        f'({other.start_time.strftime("%H:%M")}–{other.end_time.strftime("%H:%M")}).'
                    )

        if self.slot_date and self.start_time and self.block_id:
            dt_start = datetime.combine(self.slot_date, self.start_time)
            dt_end = dt_start + timedelta(hours=2)
            existing_sessions = ClassSession.objects.filter(
                tutor=self.block.tutor,
                scheduled_date=self.slot_date,
                status='confirmed',
            )
            for session in existing_sessions:
                s_start = datetime.combine(self.slot_date, session.scheduled_time)
                s_end = s_start + timedelta(minutes=120)
                if dt_start < s_end and s_start < dt_end:
                    raise ValidationError(
                        f'Este horario choca con una sesión ya confirmada a las '
                        f'{session.scheduled_time.strftime("%H:%M")}.'
                    )





class ClassSession(models.Model):
    """
    Sesiones de clase entre tutores y estudiantes.

    Constraints:
    - tutor/client: Foreign keys with limit_choices_to for user_type validation
    - duration: 60-180 minutes (validated in clean method and via validators)
    - status: Limited to predefined choices
    - rating fields: 1-5 star scale (validated)
    - Ensures referential integrity via CASCADE delete
    """
    STATUS_CHOICES = (
        ('confirmed', 'Confirmada'),
        ('completed', 'Completada'),
    )

    MEETING_PLATFORM_CHOICES = (
        ('google_meet', 'Google Meet'),
    )

    tutor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='tutor_sessions',
        limit_choices_to={'user_type': 'tutor'},
        verbose_name='Tutor'
    )
    client = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='client_sessions',
        limit_choices_to={'user_type': 'client'},
        verbose_name='Estudiante'
    )
    subject_ref = models.ForeignKey(
        'accounts.Subject',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='class_sessions',
        verbose_name='Materia',
        help_text='FK al catálogo de materias.',
    )
    availability_slot = models.ForeignKey(
        'AvailabilitySlot',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='class_sessions',
        verbose_name='Slot de disponibilidad',
    )
    scheduled_date = models.DateField(
        verbose_name='Fecha',
        help_text='Fecha programada de la sesión'
    )
    scheduled_time = models.TimeField(
        verbose_name='Hora',
        help_text='Hora programada (UTC-5 Ecuador)'
    )
    duration = models.IntegerField(
        default=60,
        verbose_name='Duración (minutos)',
        validators=[MinValueValidator(60), MaxValueValidator(180)]
    )
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default='confirmed',
        verbose_name='Estado'
    )

    # Meeting Platform Fields
    meeting_platform = models.CharField(
        max_length=20,
        choices=MEETING_PLATFORM_CHOICES,
        default='google_meet',
        verbose_name='Plataforma de Reunión'
    )
    meeting_url = models.URLField(
        blank=True,
        null=True,
        verbose_name='URL de Reunión'
    )
    meeting_id = models.CharField(
        max_length=200,
        blank=True,
        null=True,
        verbose_name='ID de Reunión'
    )
    meeting_password = models.CharField(
        max_length=100,
        blank=True,
        null=True,
        verbose_name='Contraseña de Reunión'
    )
    host_join_url = models.URLField(
        blank=True,
        null=True,
        verbose_name='URL de Host'
    )
    meeting_started = models.BooleanField(
        default=False,
        verbose_name='Reunión Iniciada'
    )

    notes = models.TextField(
        blank=True,
        null=True,
        verbose_name='Notas'
    )
    cancellation_reason = models.TextField(
        blank=True,
        null=True,
        verbose_name='Motivo de cancelación'
    )
    recording_url = models.URLField(
        blank=True,
        null=True,
        max_length=500,
        verbose_name='URL del video de la clase',
        help_text='Enlace al video de la sesión (YouTube, Drive, etc.)'
    )
    video_uploaded_at = models.DateTimeField(
        blank=True,
        null=True,
        verbose_name='Video subido el'
    )
    video_expires_at = models.DateTimeField(
        blank=True,
        null=True,
        verbose_name='Video disponible hasta'
    )
    is_archived = models.BooleanField(
        default=False,
        verbose_name='Sesión archivada',
        help_text='Las sesiones archivadas no aparecen en el dashboard activo'
    )
    archived_at = models.DateTimeField(
        blank=True,
        null=True,
        verbose_name='Archivada el'
    )
    resources_sent_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name='Recursos enviados al estudiante el',
        help_text=(
            'Cuando el tutor envía video+PDFs+simulacro juntos '
            'desde Mis Sesiones. Por ahora solo controla la '
            'visibilidad del simulacro para el estudiante.'
        ),
    )
    commission_auto_released_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name='Comisión liberada automáticamente el',
        help_text='Idempotency guard — evita re-liberar o re-enviar email.'
    )

    # Calificaciones post-sesión
    student_rating = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        verbose_name='Calificación del estudiante al tutor',
        help_text='★ 1-5',
        validators=[MinValueValidator(1), MaxValueValidator(5)]
    )
    student_rating_comment = models.TextField(
        blank=True,
        null=True,
        verbose_name='Comentario del estudiante'
    )
    student_rated_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name='Calificado por estudiante el'
    )
    tutor_rating = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        verbose_name='Calificación del tutor al estudiante',
        help_text='★ 1-5',
        validators=[MinValueValidator(1), MaxValueValidator(5)]
    )
    tutor_rating_comment = models.TextField(
        blank=True,
        null=True,
        verbose_name='Comentario del tutor'
    )
    tutor_rated_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name='Calificado por tutor el'
    )
    tutor_ai_context = models.TextField(
        blank=True,
        null=True,
        verbose_name='Contexto para IA',
        help_text='Indicaciones opcionales del tutor para orientar la generación del simulacro (máx 500 caracteres)',
        validators=[MaxLengthValidator(500)]
    )

    # Reschedule tracking
    reschedule_count = models.IntegerField(
        default=0,
        verbose_name='Reagendamientos realizados (mes actual)',
        help_text='Reinicia el 1ro de cada mes. Máximo 3 por mes calendario.'
    )
    reschedule_count_month = models.IntegerField(
        default=0,
        verbose_name='Mes del conteo de reagendamientos (1-12)',
        help_text='Mes calendario en que se registraron los reagendamientos actuales.'
    )
    reschedule_count_year = models.IntegerField(
        default=0,
        verbose_name='Año del conteo de reagendamientos',
        help_text='Año en que se registraron los reagendamientos actuales.'
    )
    original_scheduled_date = models.DateField(
        null=True, blank=True,
        verbose_name='Fecha original de la sesión',
        help_text='Fecha original antes del primer reagendamiento. No se actualiza en reagendamientos subsiguientes.'
    )
    original_scheduled_time = models.TimeField(
        null=True, blank=True,
        verbose_name='Hora original de la sesión',
        help_text='Hora original antes del primer reagendamiento. No se actualiza en reagendamientos subsiguientes.'
    )
    is_rescheduled = models.BooleanField(
        default=False,
        verbose_name='Fue reagendada',
        help_text='True si la sesión ha sido reagendada al menos una vez.'
    )
    student_reschedule_used = models.BooleanField(
        default=False,
        verbose_name='Estudiante usó su reagendamiento',
        help_text='True if the student has already rescheduled this session once. Only one reschedule allowed per session per student.'
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name='Fecha de creación'
    )
    updated_at = models.DateTimeField(
        auto_now=True,
        verbose_name='Actualizada el'
    )

    objects = ClassSessionManager()

    class Meta:
        ordering = ['-scheduled_date', '-scheduled_time']
        verbose_name = 'Sesión de Clase'
        verbose_name_plural = 'Sesiones de Clase'
        indexes = [
            Index(fields=['tutor', 'status']),
            Index(fields=['client', 'status']),
            Index(fields=['scheduled_date', 'scheduled_time']),
            Index(fields=['status']),
            Index(fields=['is_archived']),
        ]
        constraints = [
            CheckConstraint(
                condition=Q(student_rating__isnull=True) | Q(student_rating__gte=1, student_rating__lte=5),
                name='chk_classsession_student_rating_range'
            ),
            CheckConstraint(
                condition=Q(tutor_rating__isnull=True) | Q(tutor_rating__gte=1, tutor_rating__lte=5),
                name='chk_classsession_tutor_rating_range'
            ),
            CheckConstraint(
                condition=Q(duration__gte=60, duration__lte=180),
                name='chk_classsession_duration_range'
            ),
            CheckConstraint(
                condition=Q(status__in=['confirmed', 'completed']),
                name='chk_classsession_status_valid'
            ),
            UniqueConstraint(
                fields=['tutor', 'scheduled_date', 'scheduled_time'],
                condition=Q(status__in=['confirmed']),
                name='uq_classsession_tutor_no_overlap',
            ),
            CheckConstraint(
                condition=Q(meeting_platform__in=['google_meet']),
                name='chk_classsession_meeting_platform_valid',
            ),
        ]

    def __str__(self):
        return f"{self.subject_ref.name if self.subject_ref else 'Sin materia'} - {self.tutor.name} con {self.client.name} ({self.get_status_display()})"

    @property
    def has_commission_ready(self):
        """
        Verifica si los tres requisitos para liberar comisión están completos:
        1. video_url guardado en DB
        2. Al menos 1 PDF subido
        3. Simulator.status == APPROVED
        """
        # Only the tutor's own uploads release commission; student booking
        # attachments also default to pdf_material and must not count.
        has_video = self.materials.filter(
            material_type='video_url', uploaded_by=self.tutor
        ).exclude(url__isnull=True).exclude(url='').exists()
        has_pdf = self.materials.filter(
            material_type='pdf_material', uploaded_by=self.tutor
        ).exists()
        has_approved_sim = self.simulators.filter(status='approved').exists()
        return has_video and has_pdf and has_approved_sim

    @property
    def resources_sent(self):
        """True si el tutor ya envió recursos+simulacro al estudiante."""
        return self.resources_sent_at is not None

    @property
    def end_time(self):
        """Session end time computed from scheduled start + duration minutes."""
        start = datetime.combine(self.scheduled_date, self.scheduled_time)
        return (start + timedelta(minutes=self.duration)).time()

    def has_report_from(self, role):
        """True si ya existe un reporte de este rol ('student'/'tutor') para la sesión."""
        return self.reports.filter(reporter_role=role).exists()

    @classmethod
    def cancel_future_confirmed_for(cls, user, *, as_tutor):
        # ClassSession's student-side FK is named 'client', unlike Report's 'student'.
        field = 'tutor' if as_tutor else 'client'
        cls.objects.filter(
            **{field: user},
            status='confirmed',
            scheduled_date__gte=timezone.now().date(),
        ).delete()

    def try_auto_release_commission(self):
        """
        Automatic commission release: if all three requirements are met,
        mark the Payment as 'released' and notify the tutor.
        Idempotent — safe to call repeatedly.
        """
        if self.commission_auto_released_at:
            return
        if not self.has_commission_ready:
            return
        tutor_profile, _ = TutorProfile.objects.get_or_create_for_user(self.tutor)
        if not tutor_profile.has_payout_account:
            logger.warning(
                f'Tutor {self.tutor.id} ({self.tutor.email}) has no payout account. '
                f'Cannot auto-release commission for session {self.id}.'
            )
            return
        try:
            with transaction.atomic():
                payment = self.payment
                payment.status = 'released'
                payment.released_at = timezone.now()
                payment.save(update_fields=['status', 'released_at'])
                self.commission_auto_released_at = timezone.now()
                self.save(update_fields=['commission_auto_released_at'])
        except Exception:
            logger.exception(f'Failed to auto-release commission for session {self.id}')
            raise
        try:
            send_commission_credited_email(self)
        except Exception:
            logger.exception(f'Commission released but email failed for session {self.id}')

    def clean(self):
        if self.duration and (self.duration < 60 or self.duration > 180):
            raise ValidationError({
                'duration': 'La duración debe estar entre 60 y 180 minutos.'
            })
        if self.tutor_ai_context and len(self.tutor_ai_context) > 500:
            raise ValidationError({
                'tutor_ai_context': 'Las instrucciones para la IA no pueden exceder los 500 caracteres.'
            })


@receiver(pre_delete, sender=ClassSession, dispatch_uid='classsession_free_slot')
def free_slot_on_session_delete(sender, instance, **kwargs):
    """
    Free the referenced availability slot when a session is deleted.

    A signal (not a delete() override) because queryset and CASCADE
    deletions never call Model.delete(), but they do emit pre_delete
    per instance — covering admin deletes and account-removal cascades.
    """
    slot = instance.availability_slot
    if slot is not None:
        slot.is_booked = False
        slot.save(update_fields=['is_booked'])


class PlatformConfig(models.Model):
    """
    Configuración de plataforma singleton.
    Editable desde admin. Solo debe existir una instancia (pk=1).

    Seggrupada en secciones temáticas:
    1. Acceso y edad (student/tutor age limits)
    2. Documentos tutor (CV, credenciales)
    3. Documentos estudiante (ID, matrícula)
    4. Instituciones (búsqueda y entrada manual)
    5. Sesiones (límites de sesiones, cancelación, recordatorios)
    6. Archivos (tamaño, tipos permitidos, ratios)
    7. Video y archivado (retención, auto-archivado)
    8. Tarifa del tutor (mínimo, máximo, cooldown para cambios)

    Constraints:
    - min_student_age/min_tutor_age: >= 18 years
    - max_subjects_per_tutor: >= 1, <= 20
    - video_retention_days: >= 1
    - session_archive_days: >= 1
    - hourly_rate_min: > 0
    - hourly_rate_max: > 0
    - hourly_rate_max >= hourly_rate_min
    """

    # === SECCIÓN 1: Acceso y edad ===
    min_student_age = models.IntegerField(
        default=18,
        verbose_name='Edad mínima de estudiante',
        help_text='Edad mínima absoluta para registrarse como estudiante',
        validators=[
            MinValueValidator(18, message='Asegúrese de que este valor es mayor o igual a 18 y menor o igual a 70.'),
            MaxValueValidator(70, message='Asegúrese de que este valor es mayor o igual a 18 y menor o igual a 70.')
        ]
    )
    min_tutor_age = models.IntegerField(
        default=18,
        verbose_name='Edad mínima de tutor',
        help_text='Edad mínima para registrarse como tutor',
        validators=[
            MinValueValidator(18, message='Asegúrese de que este valor es mayor o igual a 18 y menor o igual a 70.'),
            MaxValueValidator(70, message='Asegúrese de que este valor es mayor o igual a 18 y menor o igual a 70.')
        ]
    )
    # === SECCIÓN 2: Documentos tutor ===
    require_tutor_cv = models.BooleanField(
        default=True,
        verbose_name='Exigir CV al tutor',
        help_text='CV en PDF obligatorio en el registro del tutor'
    )
    require_tutor_approval = models.BooleanField(
        default=False,
        verbose_name='Supervisión de admin en registro',
        help_text='Si está activo, el tutor debe esperar la aprobación del administrador antes de poder iniciar sesión. Si está desactivado, el tutor puede registrarse e iniciar sesión sin revisión manual.'
    )
    require_tutor_knowledge_document = models.BooleanField(
        default=False,
        verbose_name='Exigir documento de conocimiento al tutor',
        help_text='Títulos, certificados o CV académico. Activa flujo de aprobación hasta revisión del admin'
    )
    require_tutor_education_certificate = models.BooleanField(
        default=False,
        verbose_name='Exigir certificado de nivel educativo',
        help_text='Certificado que acredite el nivel educativo declarado por el tutor'
    )
    require_tutor_institutional_credential = models.BooleanField(
        default=False,
        verbose_name='Exigir credencial institucional al tutor',
        help_text='Carnet o ID de institución. Requerido si el tutor es docente activo'
    )
    require_tutor_photo = models.BooleanField(
        default=False,
        verbose_name='Exigir foto de perfil al tutor',
        help_text='Foto de perfil obligatoria en el registro del tutor'
    )
    require_tutor_id_document = models.BooleanField(
        default=False,
        verbose_name='Exigir cédula al tutor',
        help_text='Si está activo, el tutor debe subir un PDF/imagen de su cédula. Si está desactivado, el campo de cédula queda como texto libre sin validación.'
    )

    # === SECCIÓN 3: Documentos estudiante ===
    require_student_id_document = models.BooleanField(
        default=True,
        verbose_name='Exigir cédula al estudiante',
        help_text='Cédula obligatoria para estudiantes mayores de edad'
    )
    require_student_phone = models.BooleanField(
        default=False,
        verbose_name='Exigir teléfono al estudiante',
        help_text='Teléfono obligatorio en el registro de estudiantes.'
    )
    require_student_document = models.BooleanField(
        default=False,
        verbose_name='Exigir documento institucional al estudiante',
        help_text='Documento institucional genérico para el estudiante'
    )
    require_student_photo = models.BooleanField(
        default=False,
        verbose_name='Exigir foto de perfil al estudiante',
        help_text='Foto de perfil obligatoria en el registro del estudiante'
    )
    require_student_approval = models.BooleanField(
        default=False,
        verbose_name='Supervisión de admin en registro de estudiante',
        help_text='Si está activo, el estudiante debe esperar la aprobación del administrador antes de poder iniciar sesión (para verificar mayoría de edad contra el documento subido). Si está desactivado, el estudiante puede iniciar sesión sin revisión manual.'
    )

    # === SECCIÓN 4: Sesiones ===
    max_subjects_per_tutor = models.IntegerField(
        default=5,
        verbose_name='Máximo de materias por tutor',
        help_text='Cantidad máxima de materias que un tutor puede seleccionar',
        validators=[MinValueValidator(1), MaxValueValidator(20)]
    )
    session_reminder_hours = models.IntegerField(
        default=24,
        verbose_name='Horas de anticipación para recordatorio',
        help_text='Muestra banner al tutor cuando tiene sesiones en las próximas N horas',
        validators=[MinValueValidator(1), MaxValueValidator(168)]
    )

    # === SECCIÓN 5: Archivos ===
    max_file_size_mb = models.IntegerField(
        default=5,
        verbose_name='Tamaño máximo de archivo (MB)',
        help_text='Límite de tamaño por archivo subido en la plataforma',
        validators=[MinValueValidator(1), MaxValueValidator(100)]
    )
    max_session_materials = models.IntegerField(
        default=7,
        verbose_name='Máximo de archivos por sesión',
        help_text='Cantidad máxima de materiales que se pueden adjuntar a una sesión',
        validators=[MinValueValidator(1), MaxValueValidator(50)]
    )
    require_session_material_file = models.BooleanField(
        default=False,
        verbose_name='Exigir archivo en solicitud de clase',
        help_text=(
            'Controla si el campo de carga de archivo es OBLIGATORIO en la solicitud de clase. '
            'Desactivado durante pruebas y desarrollo para que los testers puedan completar '
            'el flujo sin tener un archivo PDF a mano. '
            'Activar en producción para garantizar que DeepSeek tenga material para generar '
            'el simulacro — sin archivo, la generación falla en validación.'
        ),
    )
    allowed_file_types = models.CharField(
        max_length=200,
        default='pdf,jpg,jpeg,png,doc,docx,ppt,pptx,xlsx',
        verbose_name='Tipos de archivo permitidos',
        help_text='Extensiones separadas por coma (sin puntos)'
    )
    # === SECCIÓN 6: Video y Archivado ===
    video_retention_days = models.IntegerField(
        default=7,
        verbose_name='Días de retención del video',
        help_text='Días que el video de la clase estará disponible para descarga por el estudiante',
        validators=[MinValueValidator(1), MaxValueValidator(365)]
    )
    session_archive_days = models.IntegerField(
        default=30,
        verbose_name='Días para archivar sesión completada',
        help_text='Días después de completada una sesión para que desaparezca del dashboard activo',
        validators=[MinValueValidator(7), MaxValueValidator(30)]
    )
    resource_lifecycle_days = models.PositiveIntegerField(
        default=30,
        validators=[MinValueValidator(7), MaxValueValidator(90)],
        verbose_name='Días de vida de recursos académicos',
        help_text=(
            'Días tras los cuales el simulador, su refuerzo, y los materiales '
            'de sesión (video, recurso, PDFs) dejan de estar disponibles.'
        ),
    )

    # === SECCIÓN 7: Tarifa del tutor ===
    hourly_rate_min = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=20.00,
        verbose_name='Tarifa mínima por hora (USD)',
        help_text='Piso de tarifa que puede establecer un tutor',
        validators=[MinValueValidator(20), MaxValueValidator(50)]
    )
    hourly_rate_max = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=50.00,
        verbose_name='Tarifa máxima por hora (USD)',
        help_text='Techo de tarifa que puede establecer un tutor. Las sesiones tienen duración fija de 2 horas — este es el precio total de la sesión, no una tarifa horaria variable.',
        validators=[MinValueValidator(20), MaxValueValidator(50)]
    )
    hourly_rate_cooldown_days = models.IntegerField(
        default=15,
        verbose_name='Días de bloqueo para cambio de tarifa',
        help_text='Días que debe esperar un tutor para cambiar su tarifa después de establecerla',
        validators=[MinValueValidator(15), MaxValueValidator(30)]
    )

    updated_at = models.DateTimeField(
        auto_now=True,
        verbose_name='Actualizado el'
    )

    class Meta:
        verbose_name = 'Configuración de Plataforma'
        verbose_name_plural = 'Configuración de Plataforma'
        constraints = [
            CheckConstraint(condition=Q(hourly_rate_min__gt=0), name='chk_platformconfig_hourly_rate_positive'),
            CheckConstraint(condition=Q(hourly_rate_max__gt=0), name='chk_platformconfig_hourly_rate_max_positive'),
            CheckConstraint(condition=Q(hourly_rate_max__gte=models.F('hourly_rate_min')), name='chk_platformconfig_rate_max_gte_min'),
            CheckConstraint(condition=Q(max_file_size_mb__gt=0), name='chk_platformconfig_file_size_positive'),
            CheckConstraint(condition=Q(max_session_materials__gt=0), name='chk_platformconfig_max_materials_positive'),
            CheckConstraint(condition=Q(video_retention_days__gt=0), name='chk_platformconfig_video_retention_positive'),
            CheckConstraint(condition=Q(session_archive_days__gt=0), name='chk_platformconfig_archive_days_positive'),
        ]

    def clean(self):
        super().clean()
        if self.hourly_rate_max is not None and self.hourly_rate_min is not None:
            if self.hourly_rate_max < self.hourly_rate_min:
                raise ValidationError({
                    'hourly_rate_max': 'La tarifa máxima no puede ser menor a la tarifa mínima.'
                })

    def __str__(self):
        return 'Configuración de Plataforma'

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def get_config(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj

    @classmethod
    def get_resource_cutoff(cls):
        config = cls.get_config()
        return timezone.now() - timedelta(days=config.resource_lifecycle_days)


class Institution(models.Model):
    """
    Instituciones educativas del país.

    Pobladas desde dataset MINEDUC (official Ministry of Education data).
    Entradas manuales marcadas como needs_review para validación de admin.

    Constraints:
    - name: max 300 chars
    - type: Limited to predefined institution types
    - is_manual: Boolean flag to distinguish official vs user-created entries
    - needs_review: Boolean flag for admin review queue
    """
    INSTITUTION_TYPE_CHOICES = (
        ('universidad', 'Universidad'),
        ('instituto', 'Instituto Técnico/Tecnológico'),
        ('colegio', 'Colegio'),
        ('escuela', 'Escuela'),
    )

    name = models.CharField(
        max_length=300,
        verbose_name='Nombre de la institución'
    )
    type = models.CharField(
        max_length=20,
        choices=INSTITUTION_TYPE_CHOICES,
        default='universidad',
        verbose_name='Tipo'
    )
    province = models.CharField(
        max_length=100,
        blank=True,
        default='',
        verbose_name='Provincia'
    )
    city = models.CharField(
        max_length=100,
        blank=True,
        default='',
        verbose_name='Ciudad'
    )
    is_manual = models.BooleanField(
        default=False,
        verbose_name='Ingresada manualmente',
        help_text='True si fue ingresada por un usuario, no del dataset oficial'
    )
    needs_review = models.BooleanField(
        default=False,
        verbose_name='Requiere revisión admin',
        help_text='True para entradas manuales hasta verificación'
    )
    active = models.BooleanField(
        default=True,
        verbose_name='Activa'
    )
    created_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name='Fecha de creación'
    )

    class Meta:
        verbose_name = 'Institución'
        verbose_name_plural = 'Instituciones'
        ordering = ['name']
        indexes = [
            Index(fields=['name']),
            Index(fields=['type', 'active']),
            Index(fields=['is_manual', 'needs_review']),
            Index(fields=['province', 'city']),
        ]
        constraints = [
            UniqueConstraint(fields=['name', 'type', 'city'], name='uq_institution_name_type_city'),
            CheckConstraint(
                condition=Q(type__in=['universidad', 'instituto', 'colegio', 'escuela']),
                name='chk_institution_type_valid'
            ),
        ]

    def __str__(self):
        return f"{self.name} ({self.get_type_display()})"


class SessionMaterial(models.Model):
    """
    Materiales adjuntos a una sesión de clase.

    Puede ser URL o archivo, subido por estudiante o tutor.
    Se conservan permanentemente para uso futuro del simulador IA.

    Constraints:
    - type: Limited to 'url' or 'file' (mutually exclusive via validation)
    - url/file: One should be non-null (validated at model level)
    - filename: max 255 chars
    """
    class MaterialType(models.TextChoices):
        PDF_MATERIAL = 'pdf_material', 'Material PDF'
        VIDEO_URL = 'video_url', 'URL de video de sesión'
        RESOURCE_URL = 'resource_url', 'URL de recurso extra'

    MATERIAL_TYPE_CHOICES_LEGACY = (
        ('url', 'Enlace URL'),
        ('file', 'Archivo'),
    )

    session = models.ForeignKey(
        'ClassSession',
        on_delete=models.CASCADE,
        related_name='materials',
        verbose_name='Sesión'
    )
    type = models.CharField(
        max_length=10,
        choices=MATERIAL_TYPE_CHOICES_LEGACY,
        verbose_name='Tipo (legacy)',
        help_text='Campo legacy. Usar material_type en nuevo código.'
    )
    material_type = models.CharField(
        max_length=20,
        choices=MaterialType.choices,
        default=MaterialType.PDF_MATERIAL,
        verbose_name='Tipo de material'
    )
    url = models.URLField(
        blank=True,
        null=True,
        max_length=500,
        verbose_name='URL'
    )
    file = models.FileField(
        upload_to=sanitize_s3_filename,
        blank=True,
        null=True,
        verbose_name='Archivo'
    )
    filename = models.CharField(
        max_length=255,
        blank=True,
        default='',
        verbose_name='Nombre del archivo'
    )
    text_content = models.TextField(
        blank=True,
        null=True,
        verbose_name='Contenido extraído',
        help_text=(
            'Texto extraído automáticamente del PDF al subir. '
            'Usado por el generador de simuladores como contexto del LLM.'
        ),
    )
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name='uploaded_materials',
        verbose_name='Subido por'
    )
    created_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name='Fecha de creación'
    )

    def extract_and_save_pdf_text(self) -> bool:
        """
        Extrae texto del PDF almacenado en S3 usando pdfplumber.
        Lee el archivo como stream sin descargarlo a disco.
        Guarda el resultado en self.text_content y persiste.

        Returns:
            True si la extracción fue exitosa, False si falló o no aplica.
        """
        if not self.file:
            return False

        filename = str(self.file.name).lower()
        if not filename.endswith('.pdf'):
            return False

        try:
            import pdfplumber  # heavy PDF-parsing lib — lazy import

            with self.file.open('rb') as f:
                raw = f.read()

            with pdfplumber.open(io.BytesIO(raw)) as pdf:
                pages_text = []
                for page in pdf.pages:
                    text = page.extract_text()
                    if text:
                        pages_text.append(text.strip())

            full_text = '\n\n'.join(pages_text)
            # Postgres rejects NUL bytes in text columns; pdfplumber can emit
            # them for PDFs with unmapped glyphs.
            full_text = full_text.replace('\x00', '')

            if not full_text.strip():
                logger.warning(
                    'SessionMaterial pk=%s: PDF parsed but no text extracted '
                    '(may be image-based)', self.pk
                )
                return False

            # Truncar a 50.000 caracteres para evitar prompts gigantes
            MAX_TEXT_CHARS = 50_000
            if len(full_text) > MAX_TEXT_CHARS:
                full_text = full_text[:MAX_TEXT_CHARS] + '\n[Texto truncado por longitud]'
                logger.info(
                    'SessionMaterial pk=%s: text truncated to %d chars',
                    self.pk, MAX_TEXT_CHARS
                )

            self.text_content = full_text
            self.save(update_fields=['text_content'])
            logger.info(
                'SessionMaterial pk=%s: extracted %d chars from PDF',
                self.pk, len(full_text)
            )
            return True

        except Exception as e:
            logger.error(
                'SessionMaterial pk=%s: PDF extraction failed — %s',
                self.pk, str(e), exc_info=True
            )
            return False

    class Meta:
        verbose_name = 'Material de Sesión'
        verbose_name_plural = 'Materiales de Sesión'
        ordering = ['created_at']
        indexes = [
            Index(fields=['session']),
            Index(fields=['type']),
            Index(fields=['material_type']),
            Index(fields=['uploaded_by']),
        ]
        constraints = [
            CheckConstraint(condition=Q(type__in=['url', 'file']), name='chk_sessionmaterial_type_valid'),
            CheckConstraint(
                condition=Q(material_type__in=['pdf_material', 'video_url', 'resource_url']),
                name='chk_sessionmaterial_material_type_valid',
            ),
            CheckConstraint(
                condition=(
                    Q(type='url', url__isnull=False) |
                    Q(type='file', file__gt='')
                ),
                name='chk_sessionmaterial_type_coherence',
            ),
            UniqueConstraint(
                fields=['session', 'material_type'],
                condition=Q(material_type__in=['video_url', 'resource_url']),
                name='uq_sessionmaterial_session_video_resource',
            ),
        ]

    def __str__(self):
        return f"{self.get_material_type_display()} — {self.session}"

    def clean(self):
        # Validar que video_url y resource_url tengan URL
        if self.material_type in (self.MaterialType.VIDEO_URL, self.MaterialType.RESOURCE_URL):
            if not self.url or not self.url.strip():
                raise ValidationError({'url': 'Las URLs de video y recurso deben tener un enlace válido.'})
        # Validar que PDF tenga archivo
        if self.material_type == self.MaterialType.PDF_MATERIAL and not self.file:
            raise ValidationError({'file': 'Un material PDF debe tener un archivo adjunto.'})
        super().clean()


