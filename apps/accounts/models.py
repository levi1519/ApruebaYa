from datetime import date, timedelta
from io import BytesIO

from pypdf import PdfWriter

from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.core.files.base import ContentFile
from django.core.validators import (
    EmailValidator,
    MinValueValidator,
    MaxValueValidator,
    RegexValidator,
)
from django.db import models
from django.db.models import (
    Case, CheckConstraint,Index,
    IntegerField, Q,Value,When,
)
from django.utils import timezone
from django.utils.text import slugify
from django.utils.translation import gettext_lazy as _
from .ecuador_data import PROVINCE_CHOICES


# Ecuadorian cédula and local phone numbers are exactly 10 digits.
ten_digit_validator = RegexValidator(regex=r'^\d{10}$', message='Debe tener exactamente 10 dígitos.')


class KnowledgeArea(models.Model):
    """Model for knowledge areas (e.g., Sciences, Humanities, Arts)"""
    name = models.CharField(max_length=100, unique=True, verbose_name='Nombre del Área')
    slug = models.SlugField(max_length=120, unique=True, blank=True, verbose_name='Slug')
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='Fecha de creación')

    class Meta:
        verbose_name = 'Área de Conocimiento'
        verbose_name_plural = 'Áreas de Conocimiento'
        ordering = ['name']
        indexes = [
            Index(fields=['name'],  name='acct_karea_name_idx'),
            Index(fields=['slug'],  name='acct_karea_slug_idx'),
        ]

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class SubjectManager(models.Manager):
    def get_subjects_for_grouping(self):
        return self.select_related('knowledge_area').order_by('knowledge_area__name', 'name')


class Subject(models.Model):
    """Model for subjects/materias that tutors can teach"""

    objects = SubjectManager()
    knowledge_area = models.ForeignKey(
        KnowledgeArea, on_delete=models.SET_NULL, null=True, blank=True, related_name='subjects', verbose_name='Área de Conocimiento',
    )
    name = models.CharField(max_length=100, unique=True, verbose_name='Nombre de la Materia')
    slug = models.SlugField(max_length=100, unique=True, blank=True, verbose_name='Slug')
    agent_system_prompt = models.TextField(
        blank=True, default='', verbose_name='System prompt del agente (override)',
        help_text=(
            'Override del SYSTEM_PROMPT base para generación de simulacros. '
            'Vacío = usa el prompt global definido en ai_generator.py. '
            'Permite especializar el agente por materia (ej: instrucciones LaTeX, '
            'convenciones de código, terminología específica).'
        ),
    )
    audit_system_prompt = models.TextField(
        blank=True, default='', verbose_name='System prompt del auditor (override por materia)',
        help_text=(
            'Contexto adicional para el auditor de calidad específico de esta materia. '
            'Vacío = solo usa el AUDITOR_SYSTEM_PROMPT global de ai_generator.py. '
            'Ejemplo para Cálculo: "Las preguntas deben usar notación estándar de límites. '
            'Verifica que los distractores sean errores conceptuales comunes, no absurdos."'
        ),
    )
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='Fecha de creación')

    class Meta:
        verbose_name = 'Asignatura'
        verbose_name_plural = 'Asignaturas'
        ordering = ['name']
        indexes = [
            Index(fields=['knowledge_area', 'name'], name='acct_subj_area_name_idx'),
            Index(fields=['slug'],                    name='acct_subj_slug_idx'),
        ]

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class User(AbstractUser):
    """Custom User model with user_type field"""
    USER_TYPE_CHOICES = (
        ('tutor', 'Tutor'),
        ('client', 'Cliente'),
        
    )

    email = models.EmailField(unique=True, validators=[EmailValidator()], verbose_name='Correo Electrónico')

    username = models.CharField(max_length=150, unique=True, blank=True, default='', verbose_name='Nombre de usuario')
    name = models.CharField(max_length=200, verbose_name='Nombre Completo')
    country_code = models.CharField(max_length=2, blank=True, default='', db_index=True, verbose_name='Código de País')
    user_type = models.CharField(
        max_length=10, choices=USER_TYPE_CHOICES, db_index=True, verbose_name='Tipo de Usuario',
    )
    is_active = models.BooleanField(default=True)

    # Override inherited date_joined label while preserving Django's defaults
    date_joined = models.DateTimeField(_('fecha de registro'), default=timezone.now)

    # Use email as username
    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = ['name']

    class Meta:
        verbose_name = 'Usuario'
        verbose_name_plural = 'Usuarios'
        indexes = [
            Index(fields=['user_type'],              name='acct_user_type_idx'),
            Index(fields=['country_code'],           name='acct_user_country_idx'),
            Index(fields=['user_type', 'is_active'], name='acct_user_type_active_idx'),
        ]
        constraints = [
            CheckConstraint(
                condition=Q(user_type__in=['tutor', 'client']),
                name='chk_user_user_type_valid',
            ),
            CheckConstraint(
                condition=Q(country_code='') | Q(country_code__regex=r'^[A-Z]{2}$'),
                name='chk_user_country_code_format',
            ),
        ]

    def save(self, *args, **kwargs):
        if not self.username:
            base = self.email.split('@')[0]
            username = base
            counter = 1
            while User.objects.filter(username=username).exclude(pk=self.pk).exists():
                username = f"{base}{counter}"
                counter += 1
            self.username = username
        super().save(*args, **kwargs)

    def __str__(self):
        if self.user_type:
            return f"{self.name}({self.get_user_type_display()})"
        return f"{self.name} (Admin))"


class TutorProfileManager(models.Manager):
    """
    Custom manager for TutorProfile model.
    Provides optimized queries for tutor selection and filtering.
    """
    
    def get_tutors_by_knowledge_area(self, knowledge_area_slug, active_codes=None):
        queryset = self.select_related('user').prefetch_related(
            'subjects_taught__knowledge_area'
        ).filter(
            subjects_taught__knowledge_area__slug=knowledge_area_slug,
            user__user_type='tutor',
            user__is_active=True,
            hourly_rate__isnull=False,
            hourly_rate__gt=0,
        ).distinct()
        if active_codes is not None:
            queryset = queryset.filter(user__country_code__in=active_codes)
        return queryset

    def get_tutors_fallback(self, active_codes=None):
        """Fallback queryset returning all active tutors ordered by name."""
        queryset = self.select_related('user').prefetch_related('subjects_taught').filter(
            user__user_type='tutor',
            user__is_active=True,
            hourly_rate__isnull=False,
            hourly_rate__gt=0,
        )
        if active_codes is not None:
            queryset = queryset.filter(user__country_code__in=active_codes)
        return queryset.order_by('user__name')

    def filter_by_search(self, queryset, search_query):
        """Filter tutors by name or subject."""
        if not search_query:
            return queryset
        return queryset.filter(
            Q(user__name__icontains=search_query) |
            Q(subjects_taught__name__icontains=search_query) |
            Q(subjects_taught__knowledge_area__name__icontains=search_query)
        ).distinct()

    def get_tutors_by_country_priority(self, country_code, active_codes=None):
        """
        Returns all active tutors ordered by country proximity.
        Same country first (using User.country_code), then others.
        """
        queryset = self.select_related('user').prefetch_related(
            'subjects_taught', 'subjects_taught__knowledge_area'
        ).filter(
            user__user_type='tutor',
            user__is_active=True,
            hourly_rate__isnull=False,
            hourly_rate__gt=0,
        )
        if active_codes is not None:
            queryset = queryset.filter(user__country_code__in=active_codes)
        return queryset.annotate(
            country_priority=Case(
                When(user__country_code__iexact=country_code, then=Value(1)),
                default=Value(2),
                output_field=IntegerField()
            )
        ).order_by('country_priority', 'user__name')

    def get_tutors_filtered_by_country(self, country_code, active_codes=None):
        """
        Returns active tutors from a specific country only.
        Filters by User.country_code captured at registration.
        """
        queryset = self.select_related('user').prefetch_related(
            'subjects_taught', 'subjects_taught__knowledge_area'
        ).filter(
            user__user_type='tutor',
            user__is_active=True,
            user__country_code__iexact=country_code,
            hourly_rate__isnull=False,
            hourly_rate__gt=0,
        )
        if active_codes is not None:
            queryset = queryset.filter(user__country_code__in=active_codes)
        return queryset.order_by('user__name')

    def get_profile_for_user(self, user):
        return self.select_related('user').prefetch_related('subjects_taught').get(user=user)

    def get_or_create_for_user(self, user):
        return self.get_or_create(user=user)


class ClientProfileManager(models.Manager):
    def get_profile_for_user(self, user):
        return self.select_related('user').get(user=user)

    def get_or_create_for_user(self, user):
        return self.get_or_create(user=user)


class TutorProfile(models.Model):
    """Profile for tutors with additional information"""
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='tutor_profile')
    subjects_taught = models.ManyToManyField(
        'Subject', related_name='tutors_taught', verbose_name='Materias que enseña', blank=True,
    )
    hourly_rate = models.DecimalField(
        max_digits=6, decimal_places=2, null=True, blank=True, verbose_name='Tarifa por Hora (USD)', help_text='Precio por hora de tutoría en dólares', validators=[MinValueValidator(1.00), MaxValueValidator(500.00)],
    )
    hourly_rate_updated_at = models.DateTimeField(
        blank=True, null=True, verbose_name='Tarifa actualizada el', help_text='Fecha de la última vez que el tutor estableció o modificó su tarifa',
    )
    phone_number = models.CharField(max_length=20, blank=True, null=True, validators=[ten_digit_validator], verbose_name='Número de teléfono')
    avatar = models.ImageField(
        upload_to='tutors/avatars/', blank=True, null=True, verbose_name='Foto de perfil', help_text='Sube tu foto de perfil',
    )
    bio = models.TextField(blank=True, null=True, verbose_name='Biografía')
    experience = models.TextField(blank=True, null=True, verbose_name='Experiencia')
    # Location fields for GeoRestrictionMiddleware
    city = models.CharField(max_length=100, blank=True, default='', verbose_name='Ciudad')
    province = models.CharField(max_length=100, blank=True, default='', verbose_name='Provincia')
    country = models.CharField(max_length=100, blank=True, default='', verbose_name='País')
    declared_province = models.CharField(
        max_length=100, blank=True, choices=PROVINCE_CHOICES, verbose_name='Provincia declarada',
    )
    declared_city = models.CharField(max_length=100, blank=True, verbose_name='Ciudad declarada')
    birth_date = models.DateField(null=True, blank=True, verbose_name='Fecha de nacimiento')
    cedula = models.CharField(max_length=20, blank=True, null=True, validators=[ten_digit_validator], verbose_name='Cédula / Identificación')
    university_name = models.CharField(
        max_length=200, blank=True, null=True, verbose_name='Universidad / Institución', help_text='Universidad donde enseña o trabajó',
    )
    university_url = models.URLField(
        blank=True, null=True, verbose_name='URL de la Institución', help_text='Solo para instituciones extranjeras',
    )
    linkedin_url = models.URLField(
        blank=True, null=True, verbose_name='LinkedIn', help_text='Perfil de LinkedIn (opcional). Ej: https://linkedin.com/in/tu-nombre',
    )
    is_foreign_institution = models.BooleanField(default=False, verbose_name='Institución en el extranjero')
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='Fecha de creación')
    documents_required = models.BooleanField(default=True, verbose_name='Documentos Requeridos')
    document_file = models.FileField(
        upload_to='documents/tutors/', blank=True, null=True, verbose_name='Documento (CV / Credencial)', help_text='PDF, imagen u otro archivo que acredite tu experiencia',
    )
    cv_file = models.FileField(
        upload_to='documents/tutors/cv/', blank=True, null=True, verbose_name='Currículum Vitae (PDF)', help_text='CV en formato PDF. Máximo 5MB.',
    )
    employment_status = models.CharField(
        max_length=30, blank=True, default='', verbose_name='Situación laboral', help_text='Estado laboral actual del tutor',
        choices=(
            ('desempleado', 'Desempleado / Freelancer'),
            ('empleado_no_docente', 'Empleado (no sector educativo)'),
            ('docente_activo', 'Docente activo en institución'),
        ),
    )
    education_level = models.CharField(
        max_length=20, blank=True, default='', verbose_name='Nivel de educación', help_text='Nivel educativo más alto alcanzado',
        choices=(
            ('bachiller', 'Bachiller'),
            ('tecnico', 'Técnico / Tecnólogo'),
            ('universitario', 'Universitario / Egresado'),
            ('posgrado', 'Posgrado (Maestría / Doctorado)'),
        ),
    )
    education_certificate_file = models.FileField(
        upload_to='documents/tutors/education/', blank=True, null=True, verbose_name='Certificado de nivel educativo (PDF)', help_text='Título, diploma o certificado que acredite el nivel declarado',
    )
    institution = models.ForeignKey(
        'academicTutoring.Institution', on_delete=models.SET_NULL, null=True, blank=True, related_name='tutors', verbose_name='Institución donde labora',
    )
    institutional_credential_file = models.FileField(
        upload_to='documents/tutors/institutional/', blank=True, null=True, verbose_name='Credencial institucional', help_text='Carnet o ID de la universidad/institución donde enseñas actualmente',
    )
    knowledge_document_file = models.FileField(
        upload_to='documents/tutors/knowledge/', null=True, blank=True, verbose_name='Documento de conocimientos',
    )
    id_document_file = models.FileField(
        upload_to='documents/tutors/id/', blank=True, null=True, verbose_name='Cédula de identidad (PDF o imagen)', help_text='Cédula o documento de identidad vigente',
    )
    is_approved = models.BooleanField(
        default=True, verbose_name='Tutor aprobado', help_text='Desactivar cuando documentación está pendiente de revisión',
    )
    is_banned = models.BooleanField(
        default=False, verbose_name='Baneado permanentemente', help_text='Bloquea el login del tutor de forma incondicional, independiente de is_approved.',
    )
    banned_at = models.DateTimeField(null=True, blank=True, verbose_name='Fecha de baneo')
    banned_reason = models.TextField(blank=True, verbose_name='Motivo del baneo (interno, no visible al tutor por defecto)')
    welcome_shown = models.BooleanField(default=False, verbose_name='Mensaje de bienvenida mostrado')
    headline = models.CharField(
        max_length=120, blank=True, default='', verbose_name='Titular del perfil', help_text='Tagline corto visible en el perfil. Ej: "Ing. en Sistemas · 4 años enseñando Django"',
    )
    education = models.TextField(
        max_length=400, blank=True, default='', verbose_name='Formación académica', help_text='Títulos, institución(es) y año(s) de graduación. Texto libre.',
    )
    # Payout bank account for simulated commission payments
    payout_account_number = models.CharField(
        max_length=20, blank=True, null=True, verbose_name='Número de cuenta bancaria', help_text='Simulado — solo para recibir comisiones ficticias. Nunca se muestra completo.',
    )
    payout_account_last_four = models.CharField(
        max_length=4, blank=True, null=True, verbose_name='Últimos 4 dígitos de la cuenta bancaria',
    )
    payout_account_type = models.CharField(
        max_length=20, blank=True, null=True, choices=[('ahorros', 'Ahorros'), ('corriente', 'Corriente')], verbose_name='Tipo de cuenta bancaria',
    )
    payout_account_holder_name = models.CharField(
        max_length=150, blank=True, null=True, verbose_name='Titular de la cuenta bancaria',
    )
    payout_account_bank_name = models.CharField(max_length=200, blank=True, null=True, verbose_name='Nombre del banco')
    payout_account_updated_at = models.DateTimeField(
        null=True, blank=True, verbose_name='Cuenta bancaria actualizada el',
    )

    teaching_style = models.TextField(
        max_length=350, blank=True, default='', verbose_name='Metodología de enseñanza', help_text='Cómo conduces tus sesiones: dinámica, herramientas, enfoque.',
    )
    languages = models.CharField(
        max_length=120, blank=True, default='Español', verbose_name='Idiomas de clase', help_text='Idiomas en que puedes dar clases. Ej: "Español, Inglés".',
    )
    availability_note = models.CharField(
        max_length=200, blank=True, default='', verbose_name='Nota de disponibilidad', help_text='Texto libre sobre tu disponibilidad. Ej: "Disponible fines de semana".',
    )
    technical_skills = models.CharField(
        max_length=500, blank=True, default='', verbose_name='Habilidades técnicas', help_text='Lista de tecnologías separadas por coma. Ej: "Python, Django, PostgreSQL, SQL Server".',
    )

    # Custom manager
    objects = TutorProfileManager()

    class Meta:
        verbose_name = 'Perfil de Tutor'
        verbose_name_plural = 'Perfiles de Tutores'
        indexes = [
            Index(fields=['is_approved'],                name='acct_tprof_approved_idx'),
            Index(fields=['city', 'country'],            name='acct_tprof_city_country_idx'),
            Index(fields=['hourly_rate'],                name='acct_tprof_rate_idx'),
            Index(fields=['employment_status'],          name='acct_tprof_employment_idx'),
            Index(fields=['education_level'],            name='acct_tprof_education_idx'),
            Index(fields=['hourly_rate_updated_at'],     name='acct_tprof_rate_ts_idx'),
        ]
        constraints = [
            CheckConstraint(
                condition=(
                    Q(hourly_rate__isnull=True) |
                    Q(hourly_rate__gte=1.00, hourly_rate__lte=500.00)
                ),
                name='chk_tutorprofile_hourly_rate_range',
            ),
            CheckConstraint(
                condition=Q(employment_status__in=[
                    '', 'desempleado', 'empleado_no_docente', 'docente_activo'
                ]),
                name='chk_tutorprofile_employment_status_valid',
            ),
            CheckConstraint(
                condition=Q(education_level__in=[
                    '', 'bachiller', 'tecnico', 'universitario', 'posgrado'
                ]),
                name='chk_tutorprofile_education_level_valid',
            ),
        ]

    def __str__(self):
        return f"Perfil de {self.user.name}"

    def merge_knowledge_documents(self, uploaded_files):
        """
        Merges 1-5 uploaded PDF files into a single PDF and saves the
        result to knowledge_document_file. The field itself is unchanged
        (still a single FileField) — only its content is a merged PDF
        when multiple files were uploaded.
        """
        writer = PdfWriter()
        for f in uploaded_files:
            writer.append(f)
        buffer = BytesIO()
        writer.write(buffer)
        self.knowledge_document_file.save(f'conocimientos_{self.user_id}.pdf', ContentFile(buffer.getvalue()), save=False)

    @property
    def has_payout_account(self):
        return bool(self.payout_account_number)

    @property
    def age(self):
        if not self.birth_date:
            return None
        today = date.today()
        return today.year - self.birth_date.year - ((today.month, today.day) < (self.birth_date.month, self.birth_date.day))

    @property
    def hourly_rate_cooldown_until(self):
        """Datetime when the rate can be changed again, or None if never set."""
        if not self.hourly_rate_updated_at:
            return None
        # Local import to avoid a circular dependency with academicTutoring.models,
        # which itself imports TutorProfile from this file.
        from apps.academicTutoring.models import PlatformConfig
        config = PlatformConfig.get_config()
        return self.hourly_rate_updated_at + timedelta(days=config.hourly_rate_cooldown_days)

    @property
    def hourly_rate_locked(self):
        until = self.hourly_rate_cooldown_until
        return until is not None and timezone.now() < until

    @property
    def days_until_rate_change(self):
        until = self.hourly_rate_cooldown_until
        if until is None:
            return 0
        return max(0, (until - timezone.now()).days)

    def save(self, *args, **kwargs):
        if self.payout_account_number:
            digits_only = ''.join(c for c in self.payout_account_number if c.isdigit())
            self.payout_account_number = digits_only
            if len(digits_only) >= 4:
                self.payout_account_last_four = digits_only[-4:]
            else:
                self.payout_account_last_four = digits_only
            self.payout_account_updated_at = timezone.now()
        elif self.pk:
            old = TutorProfile.objects.get(pk=self.pk)
            if old.payout_account_number and not self.payout_account_number:
                self.payout_account_last_four = None
                self.payout_account_updated_at = timezone.now()
        super().save(*args, **kwargs)


class ClientProfile(models.Model):
    """Profile for clients/students"""
    objects = ClientProfileManager()
    
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='client_profile')
    bio = models.TextField(blank=True, null=True, verbose_name='Biografía', help_text='Cuéntanos un poco sobre ti')
    phone_number = models.CharField(max_length=20, blank=True, null=True, validators=[ten_digit_validator], verbose_name='Número de teléfono')
    avatar = models.ImageField(upload_to='clients/avatars/', blank=True, null=True, verbose_name='Foto de perfil')
    # Location fields for GeoRestrictionMiddleware
    city = models.CharField(max_length=100, blank=True, default='', verbose_name='Ciudad')
    province = models.CharField(max_length=100, blank=True, default='', verbose_name='Provincia')
    country = models.CharField(max_length=100, blank=True, default='', verbose_name='País')
    declared_province = models.CharField(
        max_length=100, blank=True, choices=PROVINCE_CHOICES, verbose_name='Provincia declarada',
    )
    declared_city = models.CharField(max_length=100, blank=True, verbose_name='Ciudad declarada')
    birth_date = models.DateField(null=True, blank=True, verbose_name='Fecha de nacimiento')
    cedula = models.CharField(max_length=20, blank=True, null=True, validators=[ten_digit_validator], verbose_name='Cédula / Identificación')
    university_name = models.CharField(
        max_length=200, blank=True, null=True, verbose_name='Universidad donde estudia', help_text='Universidad actual del estudiante',
    )
    document_file = models.FileField(
        upload_to='documents/students/', blank=True, null=True, verbose_name='Documento institucional', help_text='Constancia de matrícula, carnet u otro documento de tu institución educativa',
    )
    student_type = models.CharField(
        max_length=20, blank=True, default='', verbose_name='Tipo de estudiante', help_text='¿Eres estudiante de una institución educativa o aprendiz independiente?',
        choices=(
            ('universitario', 'Estudiante universitario'),
            ('autodidacta', 'Autodidacta'),
        ),
    )
    id_document_file = models.FileField(
        upload_to='documents/students/id/', blank=True, null=True, verbose_name='Cédula de identidad (PDF o imagen)', help_text='Cédula o documento de identidad vigente',
    )
    is_banned = models.BooleanField(
        default=False, verbose_name='Baneado permanentemente', help_text='Bloquea el login del estudiante de forma incondicional.',
    )
    is_approved = models.BooleanField(
        default=True, verbose_name='Estudiante aprobado', help_text='Desactivar cuando documentación está pendiente de revisión',
    )
    banned_at = models.DateTimeField(null=True, blank=True, verbose_name='Fecha de baneo')
    banned_reason = models.TextField(blank=True, verbose_name='Motivo del baneo (interno)')
    enrollment_file = models.FileField(
        upload_to='documents/students/enrollment/', blank=True, null=True, verbose_name='Carnet o constancia de matrícula', help_text='Carnet estudiantil vigente o constancia de matrícula',
    )
    institution = models.ForeignKey(
        'academicTutoring.Institution', on_delete=models.SET_NULL, null=True, blank=True, related_name='students', verbose_name='Institución educativa',
    )
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='Fecha de creación')

    class Meta:
        verbose_name = 'Perfil de Cliente'
        verbose_name_plural = 'Perfiles de Clientes'
        indexes = [
            Index(fields=['city', 'country'],    name='acct_cprof_city_country_idx'),
            Index(fields=['student_type'],       name='acct_cprof_student_type_idx'),
            Index(fields=['is_approved'],        name='acct_cprof_approved_idx'),
        ]
        constraints = [
            CheckConstraint(
                condition=Q(student_type__in=['', 'universitario', 'autodidacta']),
                name='chk_clientprofile_student_type_valid',
            ),
        ]

    def __str__(self):
        return f"Perfil de {self.user.name}"


class Notification(models.Model):
    """In-app notification for session events."""
    recipient = models.ForeignKey(User, on_delete=models.CASCADE, related_name='notifications')
    message = models.CharField(max_length=255)
    is_read = models.BooleanField(default=False)
    read_at = models.DateTimeField(null=True, blank=True, verbose_name='Leída el')
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='Fecha de creación')

    class Meta:
        ordering = ['-created_at']
        indexes = [
            Index(fields=['recipient', 'is_read'],  name='acct_notif_recip_read_idx'),
            Index(fields=['created_at'],            name='acct_notif_created_idx'),
            Index(fields=['is_read'],               name='acct_notif_read_idx'),
        ]

    def __str__(self):
        return f"Notif→{self.recipient.name}: {self.message}"
