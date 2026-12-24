import re

from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.db import models
from django.db.models import Value
from django.db.models.functions import Coalesce
from django.http import HttpResponseRedirect
from django.utils.html import format_html

from apps.academicTutoring.models import ClassSession
from .forms import normalize_name
from .models import KnowledgeArea, ClientProfile, Notification, Subject, TutorProfile, User
from .moderation import apply_ban, lift_ban


def _avatar_html(user, avatar_field, size=40, border_color='#6C63FF',
                 border_width=2, show_hover_transition=True, box_shadow=None,
                 caption_html=None, flex_shrink=True, min_width=True, font_size=None):
    url = None
    if avatar_field:
        try:
            url = avatar_field.url
        except ValueError:
            url = None

    if url:
        match = re.search(r'/file/d/([a-zA-Z0-9_-]+)', url)
        if match:
            url = f'https://drive.google.com/uc?export=view&id={match.group(1)}'

        style_parts = [
            'border-radius:50%;',
            'object-fit:cover;',
            f'border:{border_width}px solid {border_color};',
        ]
        if flex_shrink:
            style_parts.append('flex-shrink:0;')
        style_parts.append('cursor:pointer;')
        if box_shadow:
            style_parts.append(f'box-shadow:{box_shadow};')
        img_style = ''.join(style_parts)

        if show_hover_transition:
            img_style += 'transition:opacity 0.2s;opacity:1;'
            html = format_html(
                '<a href="{}" target="_blank" title="Ver foto completa">'
                '<img src="{}" width="{}" height="{}" '
                'style="{}" '
                'onmouseover="this.style.opacity=\'0.75\'" '
                'onmouseout="this.style.opacity=\'1\'" '
                'onerror="this.parentNode.style.display=\'none\'" />'
                '</a>',
                url, url, size, size, img_style
            )
        else:
            html = format_html(
                '<a href="{}" target="_blank" title="Ver foto completa">'
                '<img src="{}" width="{}" height="{}" style="{}" />'
                '</a>',
                url, url, size, size, img_style
            )

        if caption_html:
            return format_html('{}{}', html, caption_html)
        return html

    initial = (user.name or '?')[:1].upper()
    font_size = font_size if font_size is not None else f'{size // 2}px'
    div_style_parts = [
        f'width:{size}px;',
        f'height:{size}px;',
    ]
    if min_width:
        div_style_parts.append(f'min-width:{size}px;')
    div_style_parts.extend([
        'border-radius:50%;',
        f'background:{border_color};',
        'display:flex;',
        'align-items:center;',
        'justify-content:center;',
        'color:white;',
        'font-weight:700;',
        f'font-size:{font_size};',
    ])
    if flex_shrink:
        div_style_parts.append('flex-shrink:0;')
    fallback = format_html(
        '<div style="{}">{}</div>',
        ''.join(div_style_parts), initial
    )
    if caption_html:
        return format_html('{}{}', fallback, caption_html)
    return fallback


class _UserAccessorMixin:
    """Shared full-name/email accessors used by profile admins."""

    def get_full_name(self, obj):
        return obj.user.name
    get_full_name.short_description = 'Nombre'
    get_full_name.admin_order_field = 'user__name'

    def get_email(self, obj):
        return obj.user.email
    get_email.short_description = 'Email'
    get_email.admin_order_field = 'user__email'


def _file_link(field, icon, label):
    """Render a file download link or an em-dash when no file is present."""
    if field and field.name:
        return format_html('<a href="{}" target="_blank">{} {}</a>', field.url, icon, label)
    return '—'


class _ApprovalActionsMixin:
    """Shared approve/reject action logic for profile admins."""

    def _approve_profiles(self, request, queryset, notification_message, success_noun):
        count = queryset.update(is_approved=True)
        for profile in queryset:
            Notification.objects.get_or_create(
                recipient=profile.user,
                message=notification_message
            )
        self.message_user(request, f'{count} {success_noun} aprobado(s).')

    def _reject_profiles(self, request, queryset, success_noun):
        count = queryset.update(is_approved=False)
        self.message_user(request, f'{count} {success_noun} rechazado(s).')

    def _unban_profiles(self, request, queryset, success_noun):
        count = queryset.update(is_banned=False, banned_at=None, banned_reason='')
        self.message_user(request, f'{count} {success_noun} desbaneado(s).')


class _ProfileBanButtonMixin:
    """Detail-page ban/unban button for a single profile, independent of any report."""

    ban_as_tutor = False

    def response_change(self, request, obj):
        if '_ban_profile' in request.POST:
            apply_ban(obj, 'Baneado manualmente por administracion.')
            ClassSession.cancel_future_confirmed_for(obj.user, as_tutor=self.ban_as_tutor)
            self.message_user(request, 'Usuario baneado. Sesiones futuras eliminadas.')
            return HttpResponseRedirect(request.path)
        if '_unban_profile' in request.POST:
            lift_ban(obj)
            self.message_user(request, 'Baneo levantado.')
            return HttpResponseRedirect(request.path)
        return super().response_change(request, obj)


@admin.register(KnowledgeArea)
class KnowledgeAreaAdmin(admin.ModelAdmin):
    list_display = ['name', 'slug', 'created_at']
    search_fields = ['name']
    prepopulated_fields = {'slug': ('name',)}
    readonly_fields = ['created_at']


@admin.register(Subject)
class SubjectAdmin(admin.ModelAdmin):
    list_display = ['name', 'knowledge_area', 'slug', 'created_at']
    search_fields = ['name', 'slug']
    list_filter = ['knowledge_area']
    prepopulated_fields = {'slug': ('name',)}
    readonly_fields = ['created_at']
    formfield_overrides = {
        models.TextField: {'widget': admin.widgets.AdminTextareaWidget(attrs={'rows': 15, 'cols': 100})},
    }

    fieldsets = (
        ('Identificación', {'fields': ('name', 'slug', 'knowledge_area')}),
        ('Prompt del Agente IA', {
            'fields': ('agent_system_prompt',),
            'description': 'Directivas OBLIGATORIAS específicas de esta materia que se inyectan sobre el prompt base del generador de simuladores.',
        }),
    )


class TutorProfileInline(admin.StackedInline):
    model = TutorProfile
    can_delete = False
    verbose_name_plural = 'Perfil de Tutor'
    fk_name = 'user'
    filter_horizontal = ['subjects_taught']
    fields = ['bio', 'experience', 'hourly_rate', 'phone_number', 'cedula', 'birth_date', 'city', 'province', 'country', 'declared_province', 'declared_city', 'documents_required']
    readonly_fields = ['city', 'province', 'country']


class ClientProfileInline(admin.StackedInline):
    model = ClientProfile
    can_delete = False
    verbose_name_plural = 'Perfil de Cliente'
    fk_name = 'user'
    fields = ['phone_number', 'bio', 'cedula', 'birth_date', 'city', 'province', 'country', 'declared_province', 'declared_city']
    readonly_fields = ['city', 'province', 'country']


@admin.register(ClientProfile)
class ClientProfileAdmin(_ProfileBanButtonMixin, _UserAccessorMixin, _ApprovalActionsMixin, admin.ModelAdmin):
    ban_as_tutor = False
    change_form_template = 'admin/accounts/clientprofile/change_form.html'
    list_display = ['get_full_name', 'get_email', 'is_approved', 'is_banned', 'province', 'city', 'country', 'cedula', 'declared_province', 'declared_city', 'birth_date', 'created_at']
    list_filter = ['is_approved', 'is_banned', 'student_type', 'declared_province', 'province', 'city', 'created_at']
    search_fields = ['user__name', 'user__email', 'cedula', 'phone_number']
    ordering = ['province', 'city', '-created_at']
    readonly_fields = ['created_at', 'province', 'city', 'country']
    fields = [
        'user', 'phone_number', 'bio', 'cedula', 'birth_date', 'city', 'province', 'country',
        'declared_province', 'declared_city',
        'university_name', 'student_type', 'id_document_file', 'is_approved', 'is_banned', 'banned_at', 'banned_reason',
        'enrollment_file', 'document_file', 'institution', 'created_at',
    ]
    actions = ['approve_students', 'reject_students', 'unban_students']

    def approve_students(self, request, queryset):
        self._approve_profiles(
            request, queryset,
            notification_message='Tu cuenta de estudiante ha sido aprobada. ¡Ya puedes iniciar sesión!',
            success_noun='estudiante(s)'
        )
    approve_students.short_description = 'Aprobar seleccionados'

    def reject_students(self, request, queryset):
        self._reject_profiles(request, queryset, success_noun='estudiante(s)')
    reject_students.short_description = 'Rechazar seleccionados'

    def unban_students(self, request, queryset):
        self._unban_profiles(request, queryset, success_noun='estudiante(s)')
    unban_students.short_description = 'Levantar baneo de seleccionados'

    def delete_model(self, request, obj):
        obj.user.delete()

    def delete_queryset(self, request, queryset):
        user_ids = list(queryset.values_list('user_id', flat=True))
        User.objects.filter(id__in=user_ids).delete()


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = ['get_avatar_small', 'email', 'name', 'get_role_badge', 'is_active', 'date_joined']
    list_filter = ['user_type', 'is_active', 'is_staff', 'date_joined', 'client_profile__province', 'client_profile__city', 'tutor_profile__province', 'tutor_profile__city']
    search_fields = ['email', 'name', 'username']

    fieldsets = (
        (None, {'fields': ('username', 'email', 'password')}),
        ('Información Personal', {'fields': ('name', 'user_type', 'country_code')}),
        ('Permisos', {'fields': ('is_active', 'is_staff', 'is_superuser', 'groups', 'user_permissions')}),
        ('Fechas', {'fields': ('last_login', 'date_joined')}),
    )
    add_fieldsets = (
        (None, {
            'classes': ('wide',),
            'fields': ('email', 'username', 'name', 'user_type', 'password1', 'password2'),
        }),
    )

    def save_model(self, request, obj, form, change):
        # Normalize name the same way registration does, for admin add/edit too.
        if obj.name:
            obj.name = normalize_name(obj.name)
        super().save_model(request, obj, form, change)

    def get_avatar_small(self, obj):
        avatar_field = None
        try:
            if obj.user_type == 'tutor':
                avatar_field = obj.tutor_profile.avatar
            elif obj.user_type == 'client':
                avatar_field = obj.client_profile.avatar
        except Exception:
            pass
        return _avatar_html(obj, avatar_field, size=36, border_color='#6C63FF')
    get_avatar_small.short_description = ''

    def get_role_badge(self, obj):
        colors = {'tutor': '#6C63FF', 'client': '#43D9AD'}
        labels = {'tutor': '👨‍🏫 Tutor', 'client': '🎓 Estudiante'}
        color = colors.get(obj.user_type, '#8892A4')
        label = labels.get(obj.user_type, obj.user_type or 'Admin')
        return format_html(
            '<span style="background:{};color:white;padding:3px 10px;'
            'border-radius:12px;font-size:0.8rem;font-weight:600;">{}</span>',
            color, label
        )
    get_role_badge.short_description = 'Rol'

    def get_inline_instances(self, request, obj=None):
        if not obj:
            return []
        inlines = []
        if obj.user_type == 'tutor':
            inlines.append(TutorProfileInline(self.model, self.admin_site))
        elif obj.user_type == 'client':
            inlines.append(ClientProfileInline(self.model, self.admin_site))
        return inlines

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        return qs.select_related('client_profile', 'tutor_profile').annotate(
            sort_province=Coalesce('client_profile__province', 'tutor_profile__province', Value('')),
            sort_city=Coalesce('client_profile__city', 'tutor_profile__city', Value('')),
        ).order_by('sort_province', 'sort_city', '-date_joined')


@admin.register(TutorProfile)
class TutorProfileAdmin(_ProfileBanButtonMixin, _UserAccessorMixin, _ApprovalActionsMixin, admin.ModelAdmin):
    ban_as_tutor = True
    change_form_template = 'admin/accounts/tutorprofile/change_form.html'
    list_display = [
        'get_avatar_small', 'get_full_name', 'get_email', 'is_approved', 'is_banned',
        'employment_status', 'education_level', 'get_subjects_display', 'hourly_rate',
        'get_location_display', 'get_docs_status', 'cedula', 'declared_province', 'declared_city', 'created_at',
    ]
    list_display_links = ['get_full_name']
    list_editable = ['is_approved']
    list_filter = ['is_approved', 'is_banned', 'employment_status', 'education_level', 'declared_province', 'province', 'city', 'created_at']
    search_fields = ['user__name', 'user__email', 'cedula']
    ordering = ['province', 'city', '-created_at']
    readonly_fields = [
        'created_at', 'province', 'city', 'country', 'get_avatar_preview', 'get_user_info', 'get_cv_link',
        'get_knowledge_link', 'get_credential_link', 'get_education_cert_link',
        'senescyt_helper', 'mineduc_helper', 'get_docs_status',
    ]
    filter_horizontal = ['subjects_taught']
    actions = ['approve_tutors', 'reject_tutors', 'unban_tutors']

    fieldsets = (
        ('Usuario', {'fields': ('get_avatar_preview', 'get_user_info')}),
        ('Aprobación', {'fields': ('is_approved', 'welcome_shown')}),
        ('Perfil Profesional', {
            'fields': ('bio', 'experience', 'hourly_rate', 'employment_status', 'education_level'),
        }),
        ('Materias', {'fields': ('subjects_taught',)}),
        ('Documentos', {
            'fields': ('get_cv_link', 'get_knowledge_link', 'get_credential_link', 'get_education_cert_link', 'senescyt_helper', 'mineduc_helper'),
        }),
        ('Datos Personales', {'fields': ('cedula', 'birth_date', 'phone_number', 'province', 'city', 'country', 'declared_province', 'declared_city')}),
        ('Metadatos', {'fields': ('created_at',), 'classes': ('collapse',)}),
    )

    def get_avatar_small(self, obj):
        return _avatar_html(obj.user, obj.avatar, size=36)
    get_avatar_small.short_description = ''

    def get_subjects_display(self, obj):
        subjects = list(obj.subjects_taught.all()[:3])
        return ', '.join(s.name for s in subjects) or '—'
    get_subjects_display.short_description = 'Materias'

    def get_location_display(self, obj):
        parts = [p for p in [obj.province, obj.city, obj.country] if p]
        return ', '.join(parts) or '—'
    get_location_display.short_description = 'Ubicación'

    def get_docs_status(self, obj):
        docs = [('CV', obj.cv_file), ('Conoc.', obj.knowledge_document_file), ('Cert.', obj.education_certificate_file), ('Cred.', obj.institutional_credential_file)]
        link_style = 'color:#43D9AD;font-size:0.75rem;margin-right:4px;text-decoration:none;'
        label_style = 'color:#8892A4;font-size:0.75rem;margin-right:4px;'
        missing_style = label_style + 'opacity:0.4;'
        parts = []
        for label, field in docs:
            has_doc = bool(field and field.name)
            if has_doc:
                try:
                    parts.append(format_html('<a href="{}" target="_blank" style="{}" title="Ver {}">{}</a>', field.url, link_style, label, label))
                except ValueError:
                    parts.append(format_html('<span style="{}">{}</span>', label_style, label))
            else:
                parts.append(format_html('<span style="{}">{}</span>', missing_style, label))
        return format_html('{}'.format(''.join(str(p) for p in parts)))
    get_docs_status.short_description = 'Docs'

    def get_avatar_preview(self, obj):
        if obj.avatar:
            caption = '🔍 Click para ver tamaño completo'
        else:
            caption = 'Sin foto de perfil'
        caption_html = format_html(
            '<p style="color:#8892A4;font-size:0.8rem;margin-top:6px;">{}</p>',
            caption
        )
        return _avatar_html(
            obj.user, obj.avatar, size=120, border_width=3,
            show_hover_transition=False,
            box_shadow='0 4px 15px rgba(108,99,255,0.4)',
            caption_html=caption_html,
            flex_shrink=False,
            min_width=False,
            font_size='3rem',
        )
    get_avatar_preview.short_description = 'Foto de perfil'

    def get_user_info(self, obj):
        return format_html('<strong style="font-size:1.1rem">{}</strong><br><span style="color:#8892A4">{}</span>', obj.user.name, obj.user.email)
    get_user_info.short_description = 'Usuario'

    def get_cv_link(self, obj):
        return _file_link(obj.cv_file, '📄', 'Ver CV')
    get_cv_link.short_description = 'CV'

    def get_knowledge_link(self, obj):
        return _file_link(obj.knowledge_document_file, '📄', 'Justificación')
    get_knowledge_link.short_description = 'Doc. conocimiento'

    def get_credential_link(self, obj):
        return _file_link(obj.institutional_credential_file, '🏫', 'Credencial')
    get_credential_link.short_description = 'Credencial'

    def get_education_cert_link(self, obj):
        return _file_link(obj.education_certificate_file, '🎓', 'Certificado')
    get_education_cert_link.short_description = 'Cert. educación'

    def senescyt_helper(self, obj):
        url = 'https://senescyt.info/'
        if obj.cedula:
            return format_html('<a href="{}" target="_blank">🔍 Verificar cédula {} en SENESCYT</a>', url, obj.cedula)
        return format_html('<a href="{}" target="_blank">🔍 Verificar en SENESCYT</a>', url)
    senescyt_helper.short_description = 'SENESCYT'

    def mineduc_helper(self, obj):
        url = 'https://servicios.educacion.gob.ec/titulacion25-web/faces/paginas/consulta-titulos-refrendados.xhtml'
        if obj.cedula:
            return format_html('<a href="{}" target="_blank">🔍 Verificar cédula {} en MINEDUC</a>', url, obj.cedula)
        return format_html('<a href="{}" target="_blank">🔍 Verificar en MINEDUC</a>', url)
    mineduc_helper.short_description = 'MINEDUC'

    def approve_tutors(self, request, queryset):
        self._approve_profiles(
            request, queryset,
            notification_message='Tu cuenta de tutor ha sido aprobada. ¡Ya puedes recibir estudiantes!',
            success_noun='tutor(es)'
        )
    approve_tutors.short_description = 'Aprobar seleccionados'

    def reject_tutors(self, request, queryset):
        self._reject_profiles(request, queryset, success_noun='tutor(es)')
    reject_tutors.short_description = 'Rechazar seleccionados'

    def unban_tutors(self, request, queryset):
        self._unban_profiles(request, queryset, success_noun='tutor(es)')
    unban_tutors.short_description = 'Levantar baneo de seleccionados'

    def delete_model(self, request, obj):
        obj.user.delete()

    def delete_queryset(self, request, queryset):
        user_ids = list(queryset.values_list('user_id', flat=True))
        User.objects.filter(id__in=user_ids).delete()
