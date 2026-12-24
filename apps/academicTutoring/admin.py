from django.contrib import admin
from django.http import HttpResponseRedirect
from django.urls import reverse
from django.utils import timezone
from django.utils.html import format_html, format_html_join
from .models import ClassSession, PlatformConfig, Institution, AvailabilityBlock, Report, SessionMaterial
from apps.accounts.models import TutorProfile, ClientProfile
from apps.accounts.moderation import apply_ban, lift_ban


@admin.register(AvailabilityBlock)
class AvailabilityBlockAdmin(admin.ModelAdmin):
    list_display = ['tutor', 'start_date', 'end_date', 'is_active', 'slot_count', 'created_at']
    list_filter = ['is_active']
    search_fields = ['tutor__name', 'tutor__email']
    readonly_fields = ['tutor', 'start_date', 'end_date', 'is_active', 'created_at']

    def has_add_permission(self, request):
        return False

    def slot_count(self, obj):
        return obj.slot_count
    slot_count.short_description = 'Slots'


@admin.register(ClassSession)
class ClassSessionAdmin(admin.ModelAdmin):
    """Admin configuration for ClassSession model"""
    list_display = ['subject_ref', 'tutor', 'client', 'scheduled_date', 'scheduled_time', 'status', 'created_at']
    list_filter = ['status', 'scheduled_date', 'created_at', 'tutor_rating']
    search_fields = ['subject_ref__name', 'tutor__name', 'tutor__email', 'client__name', 'client__email']
    readonly_fields = ['created_at', 'updated_at', 'meeting_url', 'simulador_entregado', 'enlaces_entregados', 'pdfs_entregados', 'commission_auto_released_at', 'tutor_rating', 'tutor_rating_comment']
    ordering = ['-scheduled_date', '-scheduled_time']
    date_hierarchy = 'scheduled_date'

    fieldsets = (
        ('Información de la Sesión', {
            'fields': ('tutor', 'client', 'subject_ref')
        }),
        ('Programación', {
            'fields': ('scheduled_date', 'scheduled_time', 'duration')
        }),
        ('Estado y Detalles', {
            'fields': ('status', 'meeting_url', 'notes', 'commission_auto_released_at')
        }),
        ('Recursos entregados', {
            'fields': ('simulador_entregado', 'enlaces_entregados', 'pdfs_entregados')
        }),
        ('Calificacion del Estudiante (solo admin)', {
            'fields': ('tutor_rating', 'tutor_rating_comment'),
        }),
        ('Metadatos', {
            'fields': ('created_at', 'updated_at'),
            'classes': ('collapse',)
        }),
    )

    def simulador_entregado(self, obj):
        sims = [s for s in obj.simulators.all() if s.simulator_type == 'diagnostic' and s.status == 'approved']
        if not sims:
            return 'Sin simulador'
        # Rejected and superseded attempts stay as history; only the approved one was delivered.
        sim = max(sims, key=lambda s: s.created_at)
        detalle = f'{sim.get_generation_status_display()} ({sim.question_count} preguntas)'
        return self._lista([(reverse('admin:simulators_simulator_change', args=[sim.pk]), sim.title, detalle)])
    simulador_entregado.short_description = 'Simulador entregado'

    def enlaces_entregados(self, obj):
        mats = [m for m in self._vigentes(obj, ('video_url', 'resource_url')) if m.url]
        if not mats:
            return 'Sin enlaces'
        return self._lista((m.url, m.get_material_type_display(), m.url) for m in mats)
    enlaces_entregados.short_description = 'Enlaces entregados'

    def pdfs_entregados(self, obj):
        mats = [m for m in self._vigentes(obj, ('pdf_material',)) if m.file]
        if not mats:
            return 'Sin PDFs'
        return self._lista((m.file.url, m.filename or m.file.name, self._origen(m, obj)) for m in mats)
    pdfs_entregados.short_description = 'PDFs entregados'

    @staticmethod
    def _vigentes(obj, material_types):
        """Non-expired materials of the given types, oldest first. Reads the prefetch cache."""
        cutoff = PlatformConfig.get_resource_cutoff()
        mats = [m for m in obj.materials.all() if m.material_type in material_types and m.created_at >= cutoff]
        return sorted(mats, key=lambda m: m.created_at)

    @staticmethod
    def _origen(material, obj):
        if material.uploaded_by_id == obj.tutor_id:
            return 'entregado obligatoriamente por el tutor'
        if material.uploaded_by_id == obj.client_id:
            return 'adjuntado opcionalmente por el estudiante al agendar'
        return 'origen desconocido'

    @staticmethod
    def _lista(rows):
        """Renders (href, label, detail) triples as a linked list."""
        return format_html(
            '<ul style="margin:0;padding-left:1em">{}</ul>',
            format_html_join('', '<li><a href="{}" target="_blank">{}</a> — {}</li>', rows)
        )

    def get_queryset(self, request):
        """Optimize queryset with select_related"""
        qs = super().get_queryset(request)
        return qs.select_related('tutor', 'client').prefetch_related('materials', 'simulators')


@admin.register(PlatformConfig)
class PlatformConfigAdmin(admin.ModelAdmin):
    list_display = ['__str__', 'updated_at']

    def has_add_permission(self, request):
        return not PlatformConfig.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False

    fieldsets = (
        ('Acceso y edad', {
            'fields': ('min_student_age', 'min_tutor_age'),
            'description': 'Controla las edades minimas.',
        }),
        ('Documentos del tutor', {
            'fields': (
                'require_tutor_cv',
                'require_tutor_approval',
                'require_tutor_knowledge_document',
                'require_tutor_education_certificate',
                'require_tutor_institutional_credential',
                'require_tutor_photo',
                'require_tutor_id_document',
            ),
            'description': (
                'Marca como requerido para que el campo sea OBLIGATORIO en el registro. '
                'Si esta desmarcado, el campo aparece en el formulario pero el tutor puede omitirlo. '
                'require_tutor_knowledge_document ademas activa el flujo de aprobacion manual.'
            ),
        }),
        ('Documentos del estudiante', {
            'fields': (
                'require_student_id_document',
                'require_student_phone',
                'require_student_document',
                'require_student_photo',
                'require_student_approval',
            ),
            'description': (
                'Marca como requerido para que el campo sea OBLIGATORIO en el registro de estudiantes. '
                'Si esta desmarcado, el campo aparece pero no bloquea el registro.'
            ),
        }),
        ('Sesiones', {
            'fields': ('max_subjects_per_tutor',),
            'description': 'Controla el límite de materias por tutor.',
        }),
        ('Materiales de Sesión', {
            'fields': (
                'max_session_materials',
                'max_file_size_mb',
                'require_session_material_file',
                'allowed_file_types',
            ),
            'description': (
                'require_session_material_file: desactivado en testing/desarrollo, '
                'activar en producción para garantizar material disponible para generación de simulacro.'
            ),
        }),
        ('Video y Archivado', {
            'fields': (
                'video_retention_days',
                'session_archive_days',
            ),
            'description': 'Controla la retención de videos y el archivado de sesiones.'
        }),
        ('Tarifa del tutor', {
            'fields': (
                'hourly_rate_min',
                'hourly_rate_max',
                'hourly_rate_cooldown_days',
            ),
            'description': 'Controla el rango y cooldown de la tarifa horaria del tutor.'
        }),
    )


@admin.register(SessionMaterial)
class SessionMaterialAdmin(admin.ModelAdmin):
    list_display = ['session', 'material_type', 'get_material_preview', 'get_tutor_province', 'get_tutor_city', 'uploaded_by', 'created_at']
    list_filter = ['material_type', 'session__tutor__tutor_profile__province', 'session__tutor__tutor_profile__city']
    search_fields = [
        'session__tutor__name', 'session__tutor__email',
        'session__client__name', 'session__client__email',
    ]
    readonly_fields = ['session', 'material_type', 'url', 'file', 'filename', 'text_content', 'uploaded_by', 'created_at']
    ordering = ['session__tutor__tutor_profile__province', 'session__tutor__tutor_profile__city', '-created_at']

    def get_tutor_province(self, obj):
        profile = getattr(obj.session.tutor, 'tutor_profile', None)
        return profile.province if profile and profile.province else '—'
    get_tutor_province.short_description = 'Provincia del tutor'

    def get_tutor_city(self, obj):
        profile = getattr(obj.session.tutor, 'tutor_profile', None)
        return profile.city if profile and profile.city else '—'
    get_tutor_city.short_description = 'Ciudad del tutor'

    def get_material_preview(self, obj):
        if obj.material_type == 'video_url' and obj.url:
            return format_html('<a href="{}" target="_blank">🎬 Ver video</a>', obj.url)
        if obj.material_type == 'resource_url' and obj.url:
            return format_html('<a href="{}" target="_blank">🔗 Recurso</a>', obj.url)
        if obj.filename:
            return obj.filename
        return '—'
    get_material_preview.short_description = 'URL / Archivo'


@admin.register(Institution)
class InstitutionAdmin(admin.ModelAdmin):
    list_display = ['name', 'type', 'province', 'city', 'needs_review', 'active']
    list_filter = ['type', 'province', 'needs_review', 'active', 'is_manual']
    search_fields = ['name', 'city', 'province']
    list_editable = ['active', 'needs_review']
    ordering = ['name']
    fieldsets = (
        ('Informacion', {
            'fields': ('name', 'type', 'province', 'city')
        }),
        ('Estado', {
            'fields': ('active', 'is_manual', 'needs_review')
        }),
    )


@admin.register(Report)
class ReportAdmin(admin.ModelAdmin):
    list_display = ['reporter_role', 'reporter_display', 'reported_display', 'reason', 'status', 'created_at']
    list_filter = ['reporter_role', 'status', 'reason', 'created_at', 'student__client_profile__province', 'student__client_profile__city', 'tutor__tutor_profile__province', 'tutor__tutor_profile__city']
    search_fields = ['student__name', 'student__email', 'tutor__name', 'tutor__email', 'details']
    readonly_fields = ['reporter_role', 'reporter_display', 'reported_display', 'reason', 'details', 'created_at']
    ordering = ['-created_at']
    actions = ['mark_no_action']
    change_form_template = 'admin/academicTutoring/report/change_form.html'

    fieldsets = (
        ('Reporte', {'fields': ('reporter_role', 'reporter_display', 'reported_display', 'reason', 'details', 'created_at')}),
        ('Revision', {'fields': ('status', 'reviewed_at', 'reviewed_by')}),
    )

    def reporter_display(self, obj):
        return f'{obj.get_reporter().name} ({obj.get_reporter_role_display()})'
    reporter_display.short_description = 'Quien reporta'

    def reported_display(self, obj):
        role = 'Tutor' if obj.reporter_role == 'student' else 'Estudiante'
        return f'{obj.get_reported_party().name} ({role})'
    reported_display.short_description = 'Reportado'

    def mark_no_action(self, request, queryset):
        updated = queryset.filter(status='pending').update(
            status='no_action', reviewed_at=timezone.now(), reviewed_by=request.user
        )
        self.message_user(request, f'{updated} reporte(s) marcados sin accion.')
    mark_no_action.short_description = 'Marcar como revisado, sin accion'

    def change_view(self, request, object_id, form_url='', extra_context=None):
        # Read-only ban states for the detail-page button labels (no profile is created here).
        extra_context = extra_context or {}
        report = self.get_object(request, object_id)
        if report is not None:
            extra_context['tutor_is_banned'] = TutorProfile.objects.filter(
                user=report.tutor, is_banned=True).exists()
            extra_context['student_is_banned'] = ClientProfile.objects.filter(
                user=report.student, is_banned=True).exists()
        return super().change_view(request, object_id, form_url, extra_context)

    def response_change(self, request, obj):
        # Detail-page ban acts on the named party directly, bypassing list-action eligibility.
        ban_map = {
            '_ban_tutor': (obj.tutor, TutorProfile, True, 'Tutor'),
            '_ban_student': (obj.student, ClientProfile, False, 'Estudiante'),
        }
        unban_map = {
            '_unban_tutor': (obj.tutor, TutorProfile, 'tutor'),
            '_unban_student': (obj.student, ClientProfile, 'estudiante'),
        }
        for name, (user, profile_model, as_tutor, label) in ban_map.items():
            if name in request.POST:
                profile, _ = profile_model.objects.get_or_create(user=user)
                apply_ban(profile, f'Reporte #{obj.pk}: {obj.get_reason_display()}')
                ClassSession.cancel_future_confirmed_for(user, as_tutor=as_tutor)
                obj.status = 'banned'
                obj.reviewed_at = timezone.now()
                obj.reviewed_by = request.user
                obj.save(update_fields=['status', 'reviewed_at', 'reviewed_by'])
                self.message_user(
                    request,
                    f'{label} baneado. Sesiones futuras eliminadas. Reporte marcado como revisado.',
                )
                return HttpResponseRedirect(request.path)
        for name, (user, profile_model, label) in unban_map.items():
            if name in request.POST:
                profile, _ = profile_model.objects.get_or_create(user=user)
                lift_ban(profile)
                self.message_user(request, f'Baneo del {label} levantado.')
                return HttpResponseRedirect(request.path)
        return super().response_change(request, obj)
