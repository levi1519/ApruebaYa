import json
from datetime import timedelta, datetime

from django.http import JsonResponse
from django.shortcuts import render, redirect
from django.contrib.auth import logout
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.contrib.auth.views import LoginView, PasswordChangeView, PasswordChangeDoneView
from django.urls import reverse
from django.views.generic import TemplateView, FormView, View
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.utils import timezone
from django.core.cache import cache
from django.db.models import Q

from .ecuador_data import PROVINCE_CITY_MAP
from .forms import (
    TutorRegistrationForm, 
    ClientRegistrationForm, 
    LoginForm, 
    TutorSubjectsForm, 
    ClientProfileEditForm, 
    TutorProfileEditForm,
    TutorPayoutAccountForm,
)
from .models import TutorProfile, ClientProfile, Notification, Subject
from . import services
from apps.academicTutoring.models import ClassSession, AvailabilityBlock, PlatformConfig, Report
from apps.simulators.models import Simulator



# ─── Login Rate Limiting ─────────────────────────────────────────

_RL_MAX_ATTEMPTS = 5
_RL_WINDOW_SECONDS = 15 * 60  # 15 minutes


def _get_client_ip(request):
    """
    Returns the real client IP.
    MUST read HTTP_X_FORWARDED_FOR first (Railway proxy sets this header).
    Falls back to REMOTE_ADDR.
    """
    xff = request.META.get('HTTP_X_FORWARDED_FOR', '')
    if xff:
        return xff.split(',')[0].strip()
    return request.META.get('REMOTE_ADDR', '127.0.0.1')


def _check_rate_limit(request):
    """
    Returns (blocked: bool, remaining_attempts: int).
    blocked MUST be True when failed attempts >= _RL_MAX_ATTEMPTS.
    """
    ip = _get_client_ip(request)
    attempts = cache.get(f'login_attempts_{ip}', 0)
    if attempts >= _RL_MAX_ATTEMPTS:
        return True, 0
    return False, _RL_MAX_ATTEMPTS - attempts


def _register_failed_attempt(request):
    """
    Increments the failed attempt counter for this IP.
    TTL MUST be set to _RL_WINDOW_SECONDS on every write (sliding window).
    """
    ip = _get_client_ip(request)
    key = f'login_attempts_{ip}'
    cache.set(key, cache.get(key, 0) + 1, _RL_WINDOW_SECONDS)


def _clear_rate_limit(request):
    """
    Deletes the failed attempt counter for this IP.
    MUST be called on every successful authentication.
    """
    ip = _get_client_ip(request)
    cache.delete(f'login_attempts_{ip}')


def _pending_approval_redirect(request, login_url_name):
    """Set the shared pending-approval warning message and redirect to the given login URL."""
    messages.warning(
        request,
        'Registro exitoso. Tu cuenta esta pendiente de aprobacion. '
        'Revisaremos tus documentos y te notificaremos por email cuando puedas acceder.'
    )
    return redirect(login_url_name)


def _get_or_create_profile(request, model_class, show_welcome_message=True):
    """Fetch or create the user's profile and optionally show the welcome message."""
    profile, created = model_class.objects.get_or_create_for_user(request.user)
    if show_welcome_message and created:
        messages.info(request, 'Tu perfil ha sido creado. Por favor completa tu información.')
    return profile

# ──────────────────────────────────────────────────────────────────────────


class RegisterChoiceView(TemplateView):
    """Generic registration view that allows users to choose their type."""
    template_name = 'accounts/register_choice.html'


class RegisterTutorView(FormView):
    """Registration view for tutors"""
    template_name = 'accounts/register_tutor.html'
    form_class = TutorRegistrationForm

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        if self.request.method in ('POST', 'PUT'):
            kwargs['files'] = self.request.FILES
        return kwargs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['config'] = PlatformConfig.get_config()
        context['province_city_map_json'] = json.dumps(PROVINCE_CITY_MAP)
        return context

    def form_valid(self, form):
        config = PlatformConfig.get_config()

        # Validar credencial institucional si declaró universidad
        university_name = form.cleaned_data.get('university_name', '').strip()
        if university_name and not form.cleaned_data.get('institutional_credential_file'):
            form.add_error('institutional_credential_file', 'Si perteneces a una institución, debes subir tu carnet o ID institucional.')
            return self.form_invalid(form)
        country_code = self.request.geo_data.get('country_code', '') if hasattr(self.request, 'geo_data') else ''
        success, user, error = services.register_tutor(self.request, form, country_code)
        if success and error == 'pending_approval':
            return _pending_approval_redirect(self.request, 'tutor_login')
        elif success:
            messages.success(self.request, 'Bienvenido! Tu cuenta de tutor ha sido creada exitosamente.')
            return redirect('tutor_dashboard')
        messages.error(self.request, 'Ocurrió un error al procesar tu registro. Por favor verifica tus archivos e intenta nuevamente.')
        return self.form_invalid(form)

    def form_invalid(self, form):
        return super().form_invalid(form)


class RegisterClientView(FormView):
    """Registration view for clients/students"""
    template_name = 'accounts/register_client.html'
    form_class = ClientRegistrationForm

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            return redirect('client_dashboard')
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        config = PlatformConfig.get_config()
        context['config'] = config
        context['require_student_id_document'] = config.require_student_id_document
        context['require_student_document'] = config.require_student_document
        context['require_student_phone'] = config.require_student_phone
        context['province_city_map_json'] = json.dumps(PROVINCE_CITY_MAP)
        return context

    def form_valid(self, form):
        country_code = self.request.geo_data.get('country_code', '') if hasattr(self.request, 'geo_data') else ''
        success, user, error = services.register_client(self.request, form, country_code)
        if success and error == 'pending_approval':
            return _pending_approval_redirect(self.request, 'student_login')
        elif success:
            messages.success(self.request, '¡Bienvenido! Tu cuenta ha sido creada exitosamente.')
            return redirect('client_dashboard')
        messages.error(self.request, 'Ocurrió un error al procesar tu registro. Por favor verifica tus archivos e intenta nuevamente.')
        return self.form_invalid(form)

    def form_invalid(self, form):
        return super().form_invalid(form)


class CustomLoginView(LoginView):
    """Generic login view used as a fallback entry point (e.g. from the registration-choice page) before the user's role is known; redirects to the correct role-specific dashboard after authentication."""
    form_class = LoginForm
    template_name = 'accounts/login.html'

    def form_valid(self, form):
        messages.success(self.request, f'¡Bienvenido de nuevo, {form.get_user().name}!')
        return super().form_valid(form)
    
    def get_success_url(self):
        """Redirect based on user role - Admin/Staff go to /admin/"""
        user = self.request.user
        
        # Superusers and staff are redirected to the Django admin panel instead of a role dashboard.
        if user.is_superuser or user.is_staff:
            return '/admin/'
        
        # Regular users go to their role-specific dashboard
        if user.user_type == 'tutor':
            return reverse('tutor_dashboard')
        else:
            return reverse('client_dashboard')


class RateLimitedLoginMixin:
    """Shared dispatch()/form_invalid() logic for role-specific login views."""

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            if request.user.user_type == 'tutor':
                return redirect('tutor_dashboard')
            return redirect('client_dashboard')
        if request.method == 'POST':
            blocked, _ = _check_rate_limit(request)
            if blocked:
                form = self.get_form()
                form.add_error(
                    None,
                    f'Demasiados intentos fallidos. '
                    f'Por favor espera {_RL_WINDOW_SECONDS // 60} minutos.'
                )
                return self.form_invalid(form)
        return super().dispatch(request, *args, **kwargs)

    def form_invalid(self, form):
        _register_failed_attempt(self.request)
        return super().form_invalid(form)


class StudentLoginView(RateLimitedLoginMixin, LoginView):
    """Login view for students"""
    form_class = LoginForm
    template_name = 'accounts/login_student.html'

    def form_valid(self, form):
        _clear_rate_limit(self.request)
        user = form.get_user()
        # Verify user is actually a student
        if user.user_type != 'client':
            form.add_error(None, 'Credenciales incorrectas.')
            return self.form_invalid(form)

        # Bloqueo de login por baneo — incondicional, independiente de PlatformConfig
        try:
            if user.client_profile.is_banned:
                form.add_error(None, 'Esta cuenta ha sido suspendida permanentemente. '
                                      'Si crees que esto es un error, comunicate con administracion.')
                return self.form_invalid(form)
        except Exception:
            pass

        config = PlatformConfig.get_config()
        if config.require_student_approval:
            try:
                if not user.client_profile.is_approved:
                    form.add_error(None, 'Tu cuenta está pendiente de aprobación por el administrador. '
                                         'Recibirás una notificación cuando sea revisada.')
                    return self.form_invalid(form)
            except Exception:
                pass
        messages.success(self.request, f'¡Bienvenido de nuevo, {user.name}!')
        return super().form_valid(form)

    def get_success_url(self):
        """Redirect based on user role - Admin/Staff go to /admin/"""
        user = self.request.user
        
        # Superusers and staff are redirected to the Django admin panel instead of a role dashboard.
        if user.is_superuser or user.is_staff:
            return '/admin/'
        
        # Regular client users go to their dashboard
        return reverse('client_dashboard')


class TutorLoginView(RateLimitedLoginMixin, LoginView):
    """Login view for tutors"""
    form_class = LoginForm
    template_name = 'accounts/login_tutor.html'

    def form_valid(self, form):
        _clear_rate_limit(self.request)
        user = form.get_user()
        # Verify user is actually a tutor
        if user.user_type != 'tutor':
            form.add_error(None, 'Credenciales incorrectas.')
            return self.form_invalid(form)
        # Bloqueo de login por baneo -- incondicional, independiente de PlatformConfig
        try:
            if user.tutor_profile.is_banned:
                form.add_error(None, 'Esta cuenta ha sido suspendida permanentemente. '
                                      'Si crees que esto es un error, comunicate con administracion.')
                return self.form_invalid(form)
        except Exception:
            pass

        # Verificar aprobacion
        config = PlatformConfig.get_config()
        try:
            profile = user.tutor_profile
            needs_approval = config.require_tutor_approval
            if needs_approval and not profile.is_approved:
                form.add_error(None,
                    'Tu cuenta esta pendiente de aprobacion. '
                    'El administrador revisara tus documentos y te notificara cuando puedas acceder.'
                )
                return self.form_invalid(form)
        except Exception:
            pass

        messages.success(self.request, f'Bienvenido de nuevo, {user.name}!')
        return super().form_valid(form)

    def get_success_url(self):
        """
        TutorLoginView always redirects to tutor_dashboard.
        This applies to ALL tutors, regardless of is_staff or is_superuser status.
        Admin users who are also tutors should access /admin/ via separate admin login.
        """
        return reverse('tutor_dashboard')


class DashboardView(LoginRequiredMixin, View):
    """Dashboard view - redirects to appropriate dashboard based on user type"""
    
    def get(self, request):
        # Superusers and staff go to the admin panel; regular users go to their role-specific dashboard.
        if request.user.is_superuser or request.user.is_staff:
            return redirect('/admin/')
        
        if request.user.user_type == 'tutor':
            return redirect('tutor_dashboard')
        else:
            return redirect('client_dashboard')


def _session_scheduled_dt(session):
    """Compute the aware scheduled datetime for a session."""
    naive_dt = datetime.combine(session.scheduled_date, session.scheduled_time)
    if timezone.is_aware(naive_dt):
        return naive_dt
    return timezone.make_aware(naive_dt)


class TutorDashboardView(LoginRequiredMixin, UserPassesTestMixin, TemplateView):
    """
    Dashboard for tutors - ONLY accessible to tutors.
    Uses ClassSessionManager for optimized queries.
    """
    template_name = 'accounts/tutor_dashboard.html'
    
    def test_func(self):
        """Only tutors can access this dashboard"""
        return self.request.user.user_type == 'tutor'
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        # Delete notifications read more than 24 hours ago; read_at can be
        # NULL on rows marked read before read_at existed — treat as expired
        Notification.objects.filter(
            recipient=self.request.user, is_read=True
        ).filter(
            Q(read_at__lt=timezone.now() - timedelta(hours=24)) | Q(read_at__isnull=True)
        ).delete()


        upcoming_qs = ClassSession.objects.get_tutor_sessions(
            self.request.user, status='confirmed'
        ).filter(resources_sent_at__isnull=True)
        # Exclude sessions past the 12h completion window — tutor can no longer complete them
        now = timezone.now()
        upcoming_qs = [
            s for s in upcoming_qs
            if _session_scheduled_dt(s) + timedelta(hours=12) >= now
        ]
        context['upcoming_sessions'] = upcoming_qs

        try:
            context['profile'] = TutorProfile.objects.get_profile_for_user(
                self.request.user
            )
        except TutorProfile.DoesNotExist:
            context['profile'] = None

        context['all_active_sessions'] = list(upcoming_qs)

        # Session reminders, time window annotations, and meeting availability
        config = PlatformConfig.get_config()
        reminder_cutoff = now + timedelta(hours=config.session_reminder_hours)
        notification_cutoff = now + timedelta(hours=24)
        upcoming_reminder = []

        for session in upcoming_qs:
            scheduled_dt = _session_scheduled_dt(session)

            # Create in-app notification if within 24h and not already sent
            reminder_key = f'reminder_sent_{session.id}'
            if now <= scheduled_dt <= notification_cutoff and not cache.get(reminder_key):
                Notification.objects.get_or_create(
                    recipient=self.request.user,
                    message=(
                        f'⏰ Recordatorio: tienes una clase de {session.subject_ref.name if session.subject_ref else "Sin materia"} '
                        f'con {session.client.name} hoy a las '
                        f'{session.scheduled_time.strftime("%H:%M")}.'
                    )
                )
                cache.set(reminder_key, True, 60 * 60 * 24)

            # Build upcoming reminder list for dashboard banner
            try:
                if now <= scheduled_dt <= reminder_cutoff:
                    upcoming_reminder.append(session)
            except Exception:
                pass

            # Complete session time window annotations (2h-12h after scheduled time)
            session.complete_window_opens = scheduled_dt + timedelta(hours=2)
            session.complete_window_closes = scheduled_dt + timedelta(hours=12)
            session.can_complete_now = session.complete_window_opens <= now <= session.complete_window_closes
            session.complete_window_expired = now > session.complete_window_closes

            # Reschedule availability: visible from confirmation until 10 min before start
            if session.reschedule_count_month != now.month or session.reschedule_count_year != now.year:
                session.reschedule_count = 0
            ten_min_before = scheduled_dt - timedelta(minutes=10)
            session.can_reschedule = (
                now < ten_min_before
                and session.reschedule_count < 3
            )
            session.can_join_meeting = ten_min_before <= now < (scheduled_dt + timedelta(hours=2))

            # File the student attached when booking, shown in the Recursos column
            session.student_material = session.materials.filter(
                uploaded_by=session.client
            ).first()

        context['upcoming_reminder'] = upcoming_reminder

        context['rescheduled_sessions'] = ClassSession.objects.filter(
            tutor=self.request.user,
            status='confirmed',
            is_rescheduled=True,
            scheduled_date__gte=timezone.now().date()
        ).order_by('scheduled_date', 'scheduled_time')

        # Completed session history (resources sent + commission released).
        # The widget only shows deliveries from the last 24h; the full
        # history lives in Mis Sesiones with its own archival window.
        historial_qs = ClassSession.objects.filter(
            tutor=self.request.user,
            is_archived=False,
            resources_sent_at__isnull=False,
            resources_sent_at__gte=timezone.now() - timedelta(hours=24),
            commission_auto_released_at__isnull=False,
        ).select_related('client', 'subject_ref').prefetch_related(
            'simulators',
        ).order_by('-scheduled_date')
        _historial_list = list(historial_qs[:5])
        for session in _historial_list:
            session.has_approved_sim = session.simulators.filter(
                status='approved'
            ).exists()
            session.has_report = session.has_report_from('tutor')
        context['historial_sessions'] = _historial_list
        context['historial_count'] = historial_qs.count()
        context['has_more_historial'] = context['historial_count'] > 5
        context['tutor_report_reason_choices'] = Report.TUTOR_REPORT_REASON_CHOICES

        try:
            profile = context.get('profile')
            if profile and not profile.welcome_shown:
                context['show_welcome'] = True
                profile.welcome_shown = True
                profile.save(update_fields=['welcome_shown'])
        except Exception:
            pass
        return context


class ClientDashboardView(LoginRequiredMixin, UserPassesTestMixin, TemplateView):
    """
    Dashboard for clients/students - ONLY accessible to clients.
    Uses ClassSessionManager for optimized queries.
    """
    template_name = 'accounts/client_dashboard.html'
    
    def test_func(self):
        """Only clients can access this dashboard"""
        return self.request.user.user_type == 'client'
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        # Delete notifications read more than 24 hours ago; read_at can be
        # NULL on rows marked read before read_at existed — treat as expired
        Notification.objects.filter(
            recipient=self.request.user, is_read=True
        ).filter(
            Q(read_at__lt=timezone.now() - timedelta(hours=24)) | Q(read_at__isnull=True)
        ).delete()

        upcoming_qs = ClassSession.objects.get_client_sessions(
            self.request.user, status='confirmed'
        )
        cutoff = timezone.now() - timedelta(hours=24)

        upcoming_list = []
        visually_completed = []

        for _s in upcoming_qs:
            _s_scheduled_dt = _session_scheduled_dt(_s)
            if _s_scheduled_dt + timedelta(hours=2) < timezone.now():
                _s.is_visually_completed = True
                visually_completed.append(_s)
                continue

            _s.can_student_reschedule = (
                not _s.student_reschedule_used
                and timezone.now() < _s_scheduled_dt - timedelta(minutes=10)
            )
            _s.can_join_meeting = (_s_scheduled_dt - timedelta(minutes=10)) <= timezone.now() < (_s_scheduled_dt + timedelta(hours=2))
            active_block = AvailabilityBlock.objects.filter(
                tutor=_s.tutor,
                end_date__gte=timezone.localdate(),
            ).first()
            if active_block:
                _s.tutor_slots = list(active_block.slots.filter(
                    is_booked=False,
                    slot_date__gte=timezone.localdate(),
                ).order_by('slot_date', 'start_time'))
                now_time = timezone.localtime().time()
                today = timezone.localdate()
                for slot in _s.tutor_slots:
                    slot.is_expired = (slot.slot_date == today and slot.start_time < now_time)
            else:
                _s.tutor_slots = []
            upcoming_list.append(_s)

        context['upcoming_sessions'] = upcoming_list
        completed_qs = ClassSession.objects.get_client_sessions(self.request.user, status='completed')
        # Undelivered sessions stay visible until resources arrive or the tutor-side
        # archival job retires them; delivered ones keep the 24h window.
        undelivered = completed_qs.filter(resources_sent_at__isnull=True, is_archived=False)
        delivered_recent = completed_qs.filter(
            resources_sent_at__isnull=False, updated_at__gte=cutoff
        ) if hasattr(ClassSession, 'updated_at') else completed_qs.filter(
            resources_sent_at__isnull=False, created_at__gte=cutoff
        )
        past_completed = list(undelivered | delivered_recent)
        context['past_sessions'] = past_completed + visually_completed
        try:
            context['profile'] = ClientProfile.objects.get_profile_for_user(
                self.request.user
            )
        except ClientProfile.DoesNotExist:
            context['profile'] = None

        # Annotate active (non-expired) materials on sessions
        resource_cutoff = PlatformConfig.get_resource_cutoff()
        for session in context['upcoming_sessions']:
            session.active_materials = session.materials.filter(
                created_at__gte=resource_cutoff
            )

        # For each past session, annotate simulator status + checklist booleans.
        # Only tutor uploads count: the student's own booking attachment also
        # defaults to pdf_material and must not tick the delivery checklist.
        for session in context['past_sessions']:
            materials = list(session.materials.filter(
                created_at__gte=resource_cutoff, uploaded_by=session.tutor
            ))
            session.active_materials = materials
            has_video = False
            has_resource = False
            has_pdf = False
            for m in materials:
                if m.material_type == 'video_url':
                    has_video = True
                elif m.material_type == 'resource_url':
                    has_resource = True
                elif m.material_type == 'pdf_material':
                    has_pdf = True
            session.has_video = has_video
            session.has_resource = has_resource
            session.has_pdf = has_pdf
            pub_sim = Simulator.objects.filter(
                session=session,
                student=self.request.user,
                status__in=['published', 'pending_approval', 'approved']
            ).first()
            session.pub_simulator = pub_sim
            session.sim_approved = (
                pub_sim is not None and pub_sim.status == 'approved'
            )
            rejected_sim = Simulator.objects.filter(
                session=session,
                student=self.request.user,
                status='rejected'
            ).first()
            session.rejected_simulator = rejected_sim
            session.has_report = session.has_report_from('student')

        context['expiring_videos'] = []
        context['expired_videos'] = []
        return context


class ManageTutorSubjectsView(LoginRequiredMixin, UserPassesTestMixin, FormView):
    """
    Vista para gestión de materias del tutor.
    Uses ProfileService for business logic.
    """
    template_name = 'accounts/manage_subjects.html'
    form_class = TutorSubjectsForm
    success_url = '/accounts/tutor/dashboard/'  # Will be overridden in form_valid
    
    def test_func(self):
        """Only tutors can access this view"""
        return self.request.user.user_type == 'tutor'
    
    def get_form_kwargs(self):
        """Pass profile instance to form"""
        kwargs = super().get_form_kwargs()
        profile = _get_or_create_profile(self.request, TutorProfile)
        kwargs['instance'] = profile
        return kwargs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        subjects = Subject.objects.get_subjects_for_grouping()
        subjects_by_area = {}
        for subject in subjects:
            area_name = subject.knowledge_area.name if subject.knowledge_area else 'Sin área'
            subjects_by_area.setdefault(area_name, []).append(subject)
        context['subjects_by_area'] = subjects_by_area
        profile = _get_or_create_profile(self.request, TutorProfile, show_welcome_message=False)
        context['profile'] = profile
        context['editing'] = self.request.GET.get('edit') == '1' or self.request.method == 'POST'
        return context

    def form_valid(self, form):
        """Use services to manage tutor subjects"""
        success, _, error = services.manage_tutor_subjects(
            self.request.user,
            form
        )
        
        if success:
            messages.success(
                self.request,
                '¡Materias actualizadas exitosamente! Ahora los estudiantes podrán '
                'encontrarte cuando busquen tutores para estas materias.'
            )
            return redirect('manage_subjects')
        else:
            messages.error(
                self.request,
                f'Hubo un error al actualizar las materias: {error}'
            )
            return self.form_invalid(form)


class UserProfileView(LoginRequiredMixin, View):
    """
    Vista de perfil única que redirige al template apropiado según el tipo de usuario.
    """
    
    def get(self, request):
        if request.user.user_type == 'tutor':
            return redirect('tutor_profile')
        else:
            return redirect('client_profile')


class TutorProfileView(LoginRequiredMixin, UserPassesTestMixin, TemplateView):
    """
    Vista de perfil para tutores con gestión de materias integrada.
    """
    template_name = 'accounts/tutor_profile.html'
    
    def test_func(self):
        """Only tutors can access this view"""
        return self.request.user.user_type == 'tutor'
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        # Create profile if it doesn't exist (defensive logic)
        profile = _get_or_create_profile(self.request, TutorProfile)

        context.update({
            'user': self.request.user,
            'profile': profile,
            # URLs del perfil público — usadas por el template para los botones
            'public_profile_url': reverse('tutor_public_profile', kwargs={'tutor_id': self.request.user.pk}),
            'edit_public_profile_url': reverse('tutor_edit_public_profile'),
        })
        
        return context


class ClientProfileView(LoginRequiredMixin, UserPassesTestMixin, TemplateView):
    """
    Vista de perfil para clientes/estudiantes.
    """
    template_name = 'accounts/client_profile.html'
    
    def test_func(self):
        """Only clients can access this view"""
        return self.request.user.user_type == 'client'
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        # Create profile if it doesn't exist (defensive logic)
        profile = _get_or_create_profile(self.request, ClientProfile)

        context.update({
            'user': self.request.user,
            'profile': profile,
        })
        
        return context


class RoleDashboardTemplateMixin:
    """
    Provides the dashboard base template and accent color tokens matching
    the logged-in user's role, so one shared template can render inside
    either dashboard via a variable extends.
    """

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        is_tutor = self.request.user.user_type == 'tutor'
        context.update({
            'base_template': 'dashboard_tutor.html' if is_tutor else 'dashboard_student.html',
            'accent': 'var(--ay-secondary)' if is_tutor else 'var(--ay-primary)',
            'accent_soft': 'var(--ay-secondary-20)' if is_tutor else 'var(--ay-primary-20)',
        })
        return context


class UserPasswordChangeView(RoleDashboardTemplateMixin, PasswordChangeView):
    """
    In-app password change for both roles. Uses Django's built-in view,
    which validates the current password, runs AUTH_PASSWORD_VALIDATORS,
    and keeps the session alive after the change.
    """
    template_name = 'accounts/password_change.html'

    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        for field in form.fields.values():
            field.widget.attrs['class'] = 'form-control'
        return form


class UserPasswordChangeDoneView(RoleDashboardTemplateMixin, PasswordChangeDoneView):
    """
    Confirmation page shown after a successful password change.
    """
    template_name = 'accounts/password_change_done.html'


class EditClientProfileView(LoginRequiredMixin, UserPassesTestMixin, FormView):
    """
    Vista para editar el perfil del estudiante.
    Uses ProfileService for business logic.
    """
    template_name = 'accounts/edit_client_profile.html'
    form_class = ClientProfileEditForm
    
    def test_func(self):
        """Only clients can access this view"""
        return self.request.user.user_type == 'client'
    
    def get_form_kwargs(self):
        """Pass instance and user to form"""
        kwargs = super().get_form_kwargs()
        profile = _get_or_create_profile(self.request, ClientProfile)
        kwargs['instance'] = profile
        kwargs['user'] = self.request.user
        return kwargs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        profile = _get_or_create_profile(self.request, ClientProfile, show_welcome_message=False)
        context['profile'] = profile
        return context

    def form_valid(self, form):
        """Use services to update client profile"""
        success, _, error = services.update_client_profile(
            self.request.user,
            form
        )
        
        if success:
            messages.success(self.request, '¡Perfil actualizado exitosamente!')
            return redirect('user_profile')
        else:
            messages.error(self.request, f'Error al actualizar perfil: {error}')
            return self.form_invalid(form)


class EditTutorProfileView(LoginRequiredMixin, UserPassesTestMixin, FormView):
    """
    Vista para editar el perfil del tutor.
    Uses ProfileService for business logic.
    """
    template_name = 'accounts/edit_tutor_profile.html'
    form_class = TutorProfileEditForm
    
    def test_func(self):
        """Only tutors can access this view"""
        return self.request.user.user_type == 'tutor'
    
    def get_form_kwargs(self):
        """Pass instance and user to form"""
        kwargs = super().get_form_kwargs()
        profile = _get_or_create_profile(self.request, TutorProfile)
        kwargs['instance'] = profile
        kwargs['user'] = self.request.user
        return kwargs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        config = PlatformConfig.get_config()
        context['config'] = config
        profile = _get_or_create_profile(self.request, TutorProfile, show_welcome_message=False)
        context['profile'] = profile
        context['hourly_rate_locked'] = profile.hourly_rate_locked
        return context

    def form_valid(self, form):
        """Use services to update tutor profile"""
        success, _, error = services.update_tutor_profile(
            self.request.user,
            form
        )
        
        if success:
            messages.success(self.request, '¡Perfil actualizado exitosamente!')
            return redirect('user_profile')
        else:
            messages.error(self.request, f'Error al actualizar perfil: {error}')
            return self.form_invalid(form)


def _tutor_has_active_availability_block(user):
    return AvailabilityBlock.objects.filter(tutor=user, end_date__gte=timezone.localdate()).exists()


class TutorPayoutSettingsView(LoginRequiredMixin, UserPassesTestMixin, FormView):
    """
    Vista dedicada para que el tutor registre/edite su cuenta bancaria de cobro.
    """
    template_name = 'accounts/tutor_payout_settings.html'
    form_class = TutorPayoutAccountForm

    def test_func(self):
        return self.request.user.user_type == 'tutor'

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        profile = _get_or_create_profile(self.request, TutorProfile)
        kwargs['instance'] = profile
        return kwargs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        profile = _get_or_create_profile(self.request, TutorProfile, show_welcome_message=False)
        context['profile'] = profile
        context['has_active_block'] = _tutor_has_active_availability_block(self.request.user)
        return context

    def post(self, request, *args, **kwargs):
        # Authoritative gate: disabled inputs are trivially bypassed client-side
        if _tutor_has_active_availability_block(request.user):
            messages.error(request, 'No puedes modificar tu cuenta de cobro mientras tengas un bloque de disponibilidad activo.')
            return redirect('tutor_payout_settings')
        return super().post(request, *args, **kwargs)

    def form_valid(self, form):
        form.save()
        messages.success(self.request, '¡Cuenta bancaria de cobro actualizada exitosamente!')
        return redirect('tutor_payout_settings')


class TutorPayoutAccountDeleteView(LoginRequiredMixin, UserPassesTestMixin, View):
    """
    POST-only deletion of the tutor's payout account. Re-validates the
    active-block gate server-side: the hidden button can be bypassed
    with a direct POST, so the template conditional alone is not enough.
    """

    def test_func(self):
        return self.request.user.user_type == 'tutor'

    def post(self, request):
        profile = _get_or_create_profile(request, TutorProfile, show_welcome_message=False)
        if _tutor_has_active_availability_block(request.user):
            messages.error(request, 'No puedes eliminar tu cuenta de cobro mientras tengas un bloque de disponibilidad activo.')
        elif profile.payout_account_number:
            profile.payout_account_number = None
            profile.payout_account_last_four = None
            profile.save()
            messages.success(request, 'Cuenta bancaria de cobro eliminada exitosamente.')
        return redirect('tutor_payout_settings')


class LogoutView(View):
    """
    Logout view that redirects based on user type.
    Must capture user_type BEFORE calling logout() to clear the session.
    """

    def _do_logout(self, request):
        """Capture user type, log out, set the confirmation message, and redirect by role."""
        user_type = None
        if request.user.is_authenticated:
            user_type = getattr(request.user, 'user_type', None)

        logout(request)
        messages.info(request, 'Has cerrado sesión exitosamente.')

        # Redirect based on user type captured before logout
        if user_type == 'client':
            return redirect('student_landing')
        elif user_type == 'tutor':
            return redirect('tutor_landing')
        else:
            # Admin, staff, or unauthenticated users go to home
            return redirect('home')

    def get(self, request):
        return self._do_logout(request)

    def post(self, request):
        return self._do_logout(request)


# Backwards compatibility aliases
register_view = RegisterChoiceView.as_view()
register_tutor = RegisterTutorView.as_view()
register_client = RegisterClientView.as_view()
logout_view = LogoutView.as_view()


# ─── Notification API ──────────────────────────────────────

@login_required
def tutor_upcoming_sessions_api(request):
    """Return upcoming confirmed sessions for the authenticated tutor as JSON."""
    if request.user.user_type != 'tutor':
        return JsonResponse({'error': 'Unauthorized'}, status=403)
    from apps.academicTutoring.models import ClassSession
    now = timezone.now()
    sessions = [
        s for s in ClassSession.objects.get_tutor_sessions(
            request.user, status='confirmed'
        ).filter(resources_sent_at__isnull=True).select_related('client', 'subject_ref')
        if _session_scheduled_dt(s) + timedelta(hours=12) >= now
    ]
    data = []
    for s in sessions:
        scheduled_dt = _session_scheduled_dt(s)
        data.append({
            'id': s.pk,
            'student_name': s.client.name,
            'subject': s.subject_ref.name if s.subject_ref else 'Sin materia',
            'scheduled_date': s.scheduled_date.strftime('%d/%m/%Y'),
            'scheduled_time': s.scheduled_time.strftime('%H:%M'),
            'can_complete_now': (scheduled_dt + timedelta(hours=2)) <= now <= (scheduled_dt + timedelta(hours=12)),
            'complete_window_expired': now > (scheduled_dt + timedelta(hours=12)),
            'can_join_meeting': (scheduled_dt - timedelta(minutes=10)) <= now < (scheduled_dt + timedelta(hours=2)),
            'meeting_platform': s.get_meeting_platform_display(),
            'meeting_url': s.meeting_url or '',
            'complete_url': f'/sessions/{s.pk}/complete/',
        })
    return JsonResponse({'sessions': data})


@login_required
def client_resources_api(request):
    """Return past sessions with resource checklist flags for the authenticated student as JSON."""
    if request.user.user_type != 'client':
        return JsonResponse({'error': 'Unauthorized'}, status=403)
    from apps.academicTutoring.models import ClassSession, PlatformConfig
    config = PlatformConfig.get_config()
    resource_cutoff = PlatformConfig.get_resource_cutoff()
    now = timezone.now()
    past_sessions = list(
        ClassSession.objects.get_client_sessions(
            request.user, status='completed'
        ).select_related('tutor', 'subject_ref').prefetch_related('materials', 'simulators')
    ) + [
        s for s in ClassSession.objects.get_client_sessions(
            request.user, status='confirmed'
        ).select_related('tutor', 'subject_ref').prefetch_related('materials', 'simulators')
        if _session_scheduled_dt(s) + timedelta(hours=2) < now
    ]
    data = []
    for s in past_sessions:
        # Same tutor-only rule as the dashboard's server-rendered checklist
        materials = list(s.materials.filter(created_at__gte=resource_cutoff, uploaded_by=s.tutor))
        has_video = any(m.material_type == 'video_url' for m in materials)
        has_resource = any(m.material_type == 'resource_url' for m in materials)
        has_pdf = any(m.material_type == 'pdf_material' for m in materials)
        resources_sent = s.resources_sent_at is not None
        pub_sim = s.simulators.filter(status='approved').first()
        data.append({
            'id': s.pk,
            'subject': s.subject_ref.name if s.subject_ref else 'Sin materia',
            'tutor_name': s.tutor.name,
            'scheduled_date': s.scheduled_date.strftime('%d/%m/%Y'),
            'time_range': '%s–%s' % (s.scheduled_time.strftime('%H:%M'), s.end_time.strftime('%H:%M')),
            'has_video': has_video,
            'has_resource': has_resource,
            'has_pdf': has_pdf,
            'resources_sent': resources_sent,
            'sim_approved': pub_sim is not None,
            'sim_pk': pub_sim.pk if pub_sim else None,
        })
    return JsonResponse({'sessions': data})


@login_required
def client_upcoming_sessions_api(request):
    """Return upcoming confirmed sessions for the authenticated student as JSON,
    with time-based flags for join-meeting availability."""
    if request.user.user_type != 'client':
        return JsonResponse({'error': 'Unauthorized'}, status=403)
    now = timezone.now()
    data = []
    for s in ClassSession.objects.get_client_sessions(
        request.user, status='confirmed'
    ).select_related('tutor', 'subject_ref'):
        scheduled_dt = _session_scheduled_dt(s)
        ten_min_before = scheduled_dt - timedelta(minutes=10)
        data.append({
            'id': s.pk,
            # Signals the dashboard to move the row into the history grid
            'ended': scheduled_dt + timedelta(hours=2) < now,
            'can_join_meeting': ten_min_before <= now < (scheduled_dt + timedelta(hours=2)),
            'meeting_url': s.meeting_url or '',
            'subject': s.subject_ref.name if s.subject_ref else 'Sin materia',
            'tutor_name': s.tutor.name,
            'scheduled_date': s.scheduled_date.strftime('%d/%m/%Y'),
            'time_range': '%s–%s' % (s.scheduled_time.strftime('%H:%M'), s.end_time.strftime('%H:%M')),
        })
    return JsonResponse({'sessions': data})


@login_required
def notifications_unread_api(request):
    """Return unread notifications for the authenticated user as JSON."""
    notifications = Notification.objects.filter(
        recipient=request.user,
        is_read=False
    ).values('id', 'message', 'created_at').order_by('-created_at')[:20]
    return JsonResponse({
        'notifications': [
            {
                'id': n['id'],
                'message': n['message'],
                'created_at': n['created_at'].isoformat(),
            }
            for n in notifications
        ]
    })


# ─── Error handlers ─────────────────────────────────────────

def error_403_view(request, exception=None):
    """Custom 403 handler."""
    return render(request, '403.html', status=403)


def error_404_view(request, exception=None):
    """Custom 404 handler."""
    return render(request, '404.html', status=404)


def error_500_view(request):
    """Custom 500 handler."""
    return render(request, '500.html', status=500)
