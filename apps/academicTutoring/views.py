import os
import logging

from datetime import timedelta, datetime

from django.shortcuts import render, redirect, get_object_or_404
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db import transaction
from django.http import JsonResponse
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Count, Prefetch, Q

from django.views.generic import View, TemplateView, FormView
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.urls import reverse
from django.utils import timezone
from django.core.paginator import Paginator

from .models import ClassSession, SessionMaterial, PlatformConfig, Report, AvailabilityBlock, Institution, AvailabilitySlot
from .forms import SessionRequestForm, SessionMaterialForm, validate_material_file
from .services.availability_service import validate_session_against_availability
from .validators import validate_google_meet_url
from . import services as academic_services
from apps.accounts.models import User, TutorProfile, Notification, KnowledgeArea
from apps.accounts.mixins.roles import ClientRequiredMixin, TutorRequiredMixin
from apps.accounts.services import sanitize_filename
from apps.payments.models import Payment
from apps.simulators.models import Simulator

logger = logging.getLogger(__name__)

DATE_FORMAT = '%d/%m/%Y'
TIME_FORMAT = '%H:%M'

ECUADOR_PROVINCES = [
    ('Azuay', ['Cuenca', 'Gualaceo', 'Paute']),
    ('Bolívar', ['Guaranda', 'Chillanes']),
    ('Cañar', ['Azogues', 'Cañar', 'La Troncal']),
    ('Carchi', ['Tulcán', 'Montúfar']),
    ('Chimborazo', ['Riobamba', 'Alausí', 'Guano']),
    ('Cotopaxi', ['Latacunga', 'La Maná', 'Salcedo']),
    ('El Oro', ['Machala', 'Pasaje', 'Santa Rosa', 'Huaquillas']),
    ('Esmeraldas', ['Esmeraldas', 'Atacames', 'Quinindé']),
    ('Galápagos', ['Puerto Ayora', 'Puerto Baquerizo Moreno']),
    ('Guayas', ['Guayaquil', 'Milagro', 'Durán', 'Samborondón', 'Daule', 'El Triunfo', 'Naranjito', 'Yaguachi']),
    ('Imbabura', ['Ibarra', 'Otavalo', 'Cotacachi']),
    ('Loja', ['Loja', 'Catamayo', 'Cariamanga']),
    ('Los Ríos', ['Babahoyo', 'Quevedo', 'Ventanas', 'Vinces']),
    ('Manabí', ['Portoviejo', 'Manta', 'Chone', 'Jipijapa', 'Pedernales']),
    ('Morona Santiago', ['Macas', 'Gualaquiza']),
    ('Napo', ['Tena', 'Archidona']),
    ('Orellana', ['Francisco de Orellana', 'Loreto']),
    ('Pastaza', ['Puyo', 'Mera']),
    ('Pichincha', ['Quito', 'Cayambe', 'Rumiñahui', 'Mejía']),
    ('Santa Elena', ['Santa Elena', 'Salinas', 'La Libertad']),
    ('Santo Domingo de los Tsáchilas', ['Santo Domingo']),
    ('Sucumbíos', ['Nueva Loja', 'Shushufindi']),
    ('Tungurahua', ['Ambato', 'Baños', 'Pelileo']),
    ('Zamora Chinchipe', ['Zamora', 'Yantzaza']),
]


# Booking-time attachments are limited to PDF or image regardless of the
# broader platform-wide allowed_file_types list.
BOOKING_ALLOWED_EXTENSIONS = ['.pdf', '.jpg', '.jpeg', '.png']


def _safe_auto_release(session, view_name: str) -> None:
    """Attempt commission auto-release, logging any exception without re-raising."""
    try:
        session.try_auto_release_commission()
    except Exception:
        logger.exception(
            'auto-release after %s for session %s', view_name, session.id
        )


def _maybe_extract_pdf_text(material) -> None:
    """Trigger PDF text extraction if the material file is a PDF (soft-fail)."""
    if str(material.file.name).lower().endswith('.pdf'):
        material.extract_and_save_pdf_text()


def _make_aware_dt(date, time):
    """Combine a date and time into a timezone-aware datetime using the current timezone."""
    return timezone.make_aware(
        datetime.combine(date, time),
        timezone.get_current_timezone()
    )


def _send_reschedule_notifications(session, new_date, new_time, reschedule_number, admin_users) -> None:
    """Dispatch reschedule notifications to student, admins, and (if limit reached) tutor."""
    Notification.objects.create(
        recipient=session.client,
        message=(
            f'📅 Tu sesión de {session.subject_ref.name if session.subject_ref else "Sin materia"} '
            f'con {session.tutor.name} ha sido reagendada para el '
            f'{new_date.strftime(DATE_FORMAT)} a las {new_time.strftime(TIME_FORMAT)}.'
        )
    )
    admin_msg = (
        f'⚠️ Reagendamiento #{reschedule_number} — {session.tutor.name} reagendó la sesión '
        f'de {session.subject_ref.name if session.subject_ref else "Sin materia"} '
        f'con {session.client.name} para el {new_date.strftime(DATE_FORMAT)} a las {new_time.strftime(TIME_FORMAT)}.'
    )
    if reschedule_number == 3:
        admin_msg += ' ACCIÓN REQUERIDA: este tutor ha alcanzado el límite mensual de reagendamientos.'
    for admin in admin_users:
        Notification.objects.create(recipient=admin, message=admin_msg)
    if reschedule_number == 3:
        Notification.objects.create(
            recipient=session.tutor,
            message=(
                '⚠️ Has utilizado los 3 reagendamientos permitidos este mes. '
                'A partir de ahora no podrás reagendar más sesiones hasta el próximo mes. '
                'Si continúas llegando a este límite de forma recurrente, el equipo de ApruebaYA '
                'iniciará una revisión sobre tu disponibilidad y predisponibilidad en la plataforma, '
                'con el objetivo de proteger los intereses de los estudiantes.'
            )
        )


@login_required
def mark_notification_read(request, notif_id):
    """Mark a notification as read. Returns JSON for AJAX, redirect otherwise."""
    if request.method == 'POST':
        Notification.objects.filter(
            id=notif_id, recipient=request.user
        ).update(is_read=True, read_at=timezone.now())
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return JsonResponse({'ok': True})
    return redirect(request.META.get('HTTP_REFERER', 'dashboard'))


class GeoRootRouterView(View):
    """
    Vista que redirige a usuarios anónimos según su ubicación geográfica.
    Simplificada tras eliminación de ServiceArea.
    """

    def get(self, request):
        # Si el usuario está autenticado, redirigir según su tipo
        if request.user.is_authenticated:
            if request.user.user_type == 'tutor':
                return redirect('tutor_landing')
            else:
                return redirect('student_landing')

        # Para usuarios anónimos, usar datos de geolocalización del middleware
        geo_data = getattr(request, 'geo_data', None)

        if not geo_data:
            geo_data = request.session.get('geo_data', {})

        country_config = geo_data.get('country_config')

        if not country_config or not country_config.get('active'):
            return redirect('landing')

        # Serve the dual-role landing at the root itself, keeping the URL at /
        return render(request, 'core/landing.html')


def landing_page(request):
    """Landing page with registration options"""
    return render(request, 'core/landing.html')


def geo_blocked_page(request):
    """Static notice shown to visitors outside the service area"""
    return render(request, 'core/geo_blocked.html')


def student_landing_view(request):
    """Landing page for students"""
    if request.user.is_authenticated:
        if request.user.user_type == 'tutor':
            return redirect('tutor_dashboard')
        return redirect('client_dashboard')
    return render(request, 'landing/student_landing.html', {'user_type': 'Estudiante'})


def tutor_landing_view(request):
    """Landing page for tutors"""
    if request.user.is_authenticated:
        if request.user.user_type == 'tutor':
            return redirect('tutor_dashboard')
        return redirect('client_dashboard')
    return render(request, 'landing/tutor_landing.html', {'user_type': 'Tutor'})


class TutorSelectionView(ClientRequiredMixin, TemplateView):
    """
    View for clients to see and select tutors with geographical prioritization.
    Uses TutorProfileManager for optimized queries.
    """
    template_name = 'core/tutor_selection.html'
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        try:
            client_country = self.request.user.country_code or ''
        except Exception:
            client_country = ''

        active_codes = ['EC']  # Ecuador MVP — CLEAN-002

        search_query         = self.request.GET.get('search', '')
        province_filter      = self.request.GET.get('province', '').strip()
        city_filter          = self.request.GET.get('city', '').strip()
        knowledge_area_slug  = self.request.GET.get('knowledge_area', '')
        subject_filter       = self.request.GET.get('subject', '').strip()

        # Base queryset
        base_tutors_qs = TutorProfile.objects.get_tutors_fallback(
            active_codes=['EC']
        )
        if city_filter:
            tutors_qs = base_tutors_qs.filter(city__icontains=city_filter)
        elif province_filter:
            tutors_qs = base_tutors_qs.filter(country__icontains='Ecuador')
        elif client_country:
            tutors_qs = TutorProfile.objects.get_tutors_by_country_priority(
                client_country, active_codes=active_codes
            )
        else:
            tutors_qs = base_tutors_qs

        # Filtro por área
        if knowledge_area_slug:
            tutors_qs = TutorProfile.objects.get_tutors_by_knowledge_area(
                knowledge_area_slug, active_codes=active_codes
            )

        # Filtro por materia específica
        if subject_filter:
            tutors_qs = tutors_qs.filter(
                subjects_taught__name__icontains=subject_filter
            ).distinct()

        # Filtro por búsqueda libre
        tutors_qs = TutorProfile.objects.filter_by_search(tutors_qs, search_query)

        # REGLA DE NEGOCIO: tutor visible SOLO si tiene tarifa Y materias configuradas
        tutors_qs = tutors_qs.filter(
            hourly_rate__isnull=False,
            hourly_rate__gt=0,
        ).exclude(subjects_taught=None)
        tutors_qs = tutors_qs.annotate(
            num_subjects=Count('subjects_taught')
        ).filter(num_subjects__gt=0)

        # Paginación de tutores
        paginator = Paginator(tutors_qs, 12)
        page_number = self.request.GET.get('page', 1)
        try:
            page_obj = paginator.page(page_number)
        except (PageNotAnInteger, EmptyPage):
            page_obj = paginator.page(1)

        context.update({
            'tutors':            page_obj,
            'paginator':         paginator,
            'page_obj':          page_obj,
            'is_paginated':      paginator.num_pages > 1,
            'client_country':    client_country,
            'search_query':      search_query,
            'province_filter':   province_filter,
            'city_filter':       city_filter,
            'knowledge_area_filter': knowledge_area_slug,
            'knowledge_areas':   KnowledgeArea.objects.prefetch_related('subjects').filter(subjects__isnull=False).distinct().order_by('name'),
            'ecuador_provinces': ECUADOR_PROVINCES,
        })

        return context


class RequestSessionView(ClientRequiredMixin, FormView):
    """
    View for clients to request a new session with a specific tutor.
    Uses SessionService for business logic.
    """
    template_name = 'core/request_session.html'
    form_class = SessionRequestForm
    
    def dispatch(self, request, *args, **kwargs):
        """Get tutor from URL parameter"""
        self.tutor = get_object_or_404(
            User.objects.select_related('tutor_profile'),
            id=kwargs['tutor_id'],
            user_type='tutor',
            is_active=True
        )
        return super().dispatch(request, *args, **kwargs)
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        config = PlatformConfig.get_config()
        context.update({
            'tutor': self.tutor,
            'tutor_profile': getattr(self.tutor, 'tutor_profile', None),
            'tutor_subjects': getattr(self.tutor, 'tutor_profile', None).subjects_taught.all() if getattr(self.tutor, 'tutor_profile', None) else [],
            'material_form': SessionMaterialForm(),
            'config': config,
        })
        return context
    
    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['tutor'] = self.tutor
        return kwargs
    
    def form_valid(self, form):
        """Use academic_services to create session — pago simulado, confirmacion inmediata"""
        config = PlatformConfig.get_config()
        uploaded_files = self.request.FILES.getlist('material_file')
        if len(uploaded_files) > 1:
            form.add_error(None, 'Solo puedes adjuntar un archivo PDF de material.')
            return self.form_invalid(form)
        if config.require_session_material_file and not uploaded_files:
            form.add_error(None, 'Debes subir un archivo de material para solicitar la clase.')
            return self.form_invalid(form)
        if uploaded_files:
            file_error = validate_material_file(uploaded_files[0], config, BOOKING_ALLOWED_EXTENSIONS)
            if file_error:
                form.add_error(None, file_error)
                return self.form_invalid(form)

        card_number = self.request.POST.get('card_number', '').strip()
        card_expiry = self.request.POST.get('card_expiry', '').strip()
        card_cvc = self.request.POST.get('card_cvc', '').strip()

        if not card_number or not card_expiry or not card_cvc:
            form.add_error(None, 'Debes completar todos los datos de la tarjeta para procesar el pago.')
            return self.form_invalid(form)

        if len(card_cvc) != 3 or not card_cvc.isdigit():
            form.add_error(None, 'El código CVC debe tener 3 dígitos.')
            return self.form_invalid(form)

        digits_only = card_number.replace(' ', '')
        card_last_four = digits_only[-4:] if len(digits_only) >= 4 else digits_only

        scheduled_date = form.cleaned_data.get('resolved_scheduled_date')
        scheduled_time = form.cleaned_data.get('resolved_scheduled_time')
        slot = form.cleaned_data.get('availability_slot')
        if not scheduled_date or not scheduled_time:
            messages.error(self.request, 'Error al resolver el horario. Por favor selecciona una fecha y horario válidos.')
            return self.form_invalid(form)

        with transaction.atomic():
            session = form.save(commit=False)
            session.tutor = self.tutor
            session.client = self.request.user
            session.status = 'confirmed'
            session.scheduled_date = scheduled_date
            session.scheduled_time = scheduled_time
            session.availability_slot = slot
            session.duration = form.cleaned_data['duration']
            session.save()
            form.save_m2m()

            slot.is_booked = True
            slot.save(update_fields=['is_booked'])

            tutor_profile = getattr(self.tutor, 'tutor_profile', None)
            session_price = tutor_profile.hourly_rate if tutor_profile and tutor_profile.hourly_rate else 20
            Payment.objects.create(
                session=session,
                amount=session_price,
                card_last_four=card_last_four,
                card_expiry=card_expiry,
                client_transaction_id=f'SIMULATED-{session.pk}',
                status='paid'
            )

            if uploaded_files:
                material = SessionMaterial.objects.create(
                    session=session,
                    type='file',
                    file=uploaded_files[0],
                    filename=uploaded_files[0].name,
                    uploaded_by=self.request.user
                )
                # Savepoint so an extraction-time DB error can't poison the
                # booking transaction (a failed save marks it needs_rollback
                # even when the exception is caught).
                with transaction.atomic():
                    _maybe_extract_pdf_text(material)

            _safe_auto_release(session, 'RequestSessionView')

        messages.success(
            self.request,
            f'¡Pago procesado y sesión confirmada con {session.tutor.name}!'
        )
        return redirect('client_dashboard')


class FileReportView(LoginRequiredMixin, UserPassesTestMixin, View):
    """Permite a un estudiante reportar a un tutor. Anonimo para el tutor."""

    def test_func(self):
        return self.request.user.user_type == 'client'

    def post(self, request, *args, **kwargs):

        tutor_id = request.POST.get('tutor_id')
        session_id = request.POST.get('session_id')
        reason = request.POST.get('reason', '').strip()
        details = request.POST.get('details', '').strip()

        if not reason or not details:
            messages.error(request, 'Debes completar el motivo y los detalles del reporte.')
            return redirect('client_dashboard')

        tutor = get_object_or_404(User, pk=tutor_id, user_type='tutor')

        session = None
        if session_id:
            session = get_object_or_404(
                ClassSession,
                pk=session_id,
                client=request.user,
                tutor=tutor,
            )
            if Report.objects.filter(session=session, reporter_role='student').exists():
                messages.error(request, 'Ya existe un reporte para esta sesion.')
                return redirect('client_dashboard')

        Report.objects.create(
            student=request.user,
            tutor=tutor,
            reporter_role='student',
            reason=reason,
            details=details,
            session=session,
        )
        messages.success(request, 'Tu reporte ha sido enviado. El equipo de administracion lo revisara.')
        return redirect('client_dashboard')


class TutorReportStudentView(TutorRequiredMixin, View):
    """Permite a un tutor reportar a un estudiante desde una sesion completada."""

    def post(self, request, session_id):
        session = get_object_or_404(
            ClassSession.objects.select_related('client', 'tutor'),
            pk=session_id,
            tutor=request.user,
            status='completed'
        )

        reason = request.POST.get('reason', '').strip()
        details = request.POST.get('details', '').strip()

        valid_reasons = dict(Report.TUTOR_REPORT_REASON_CHOICES)
        if reason not in valid_reasons:
            messages.error(request, 'Debes seleccionar un motivo válido para el reporte.')
            return redirect('tutor_session_history')

        if not details:
            messages.error(request, 'Debes completar los detalles del reporte.')
            return redirect('tutor_session_history')

        if Report.objects.filter(session=session, reporter_role='tutor').exists():
            messages.error(request, 'Ya existe un reporte para esta sesion.')
            return redirect('tutor_session_history')

        report = Report(
            student=session.client,
            tutor=request.user,
            reporter_role='tutor',
            reason=reason,
            details=details,
            session=session,
        )
        try:
            report.full_clean()
            report.save()
        except Exception as exc:
            messages.error(request, f'No se pudo enviar el reporte: {exc}')
            return redirect('tutor_session_history')

        messages.success(request, 'Tu reporte ha sido enviado. El equipo de administracion lo revisara.')
        return redirect('tutor_session_history')


class CompleteSessionView(TutorRequiredMixin, View):
    """Mark a confirmed session as completed. Tutor only."""

    # Fetch and validate session ownership before dispatching
    def dispatch(self, request, *args, **kwargs):
        self.session = get_object_or_404(ClassSession, id=self.kwargs['session_id'])
        if request.user != self.session.tutor:
            raise PermissionDenied("No tienes permiso para completar esta sesion.")
        return super().dispatch(request, *args, **kwargs)

    def post(self, request, *args, **kwargs):
        session = self.session
        if session.status != 'confirmed':
            messages.warning(request, 'Solo puedes completar sesiones confirmadas.')
            return redirect('tutor_dashboard')

        scheduled_dt = _make_aware_dt(session.scheduled_date, session.scheduled_time)
        window_opens = scheduled_dt + timedelta(hours=2)
        window_closes = scheduled_dt + timedelta(hours=12)
        now = timezone.now()

        if now < window_opens:
            messages.warning(
                request,
                'Aún no puedes marcar esta sesión como completada. '
                'Podrás hacerlo a partir de 2 horas después de la hora programada.'
            )
            return redirect('tutor_dashboard')

        if now > window_closes:
            messages.error(
                request,
                'El plazo para marcar esta sesión como completada ha vencido. '
                'Comunícate con administración si necesitas resolver este caso.'
            )
            return redirect('tutor_dashboard')

        session.status = 'completed'
        session.save()
        messages.success(request, f'Sesión de {session.subject_ref.name if session.subject_ref else "Sin materia"} marcada como completada.')
        return redirect('tutor_dashboard')


class RescheduleSessionView(TutorRequiredMixin, View):
    """
    Allows a tutor to propose a new date/time for a confirmed session.
    Rules: max 3 reschedules per calendar month; only available until
    10 minutes before the originally scheduled time; new time must be
    within 1 week from now.
    """

    def dispatch(self, request, *args, **kwargs):
        self.session = get_object_or_404(ClassSession, id=kwargs['session_id'])
        if request.user != self.session.tutor:
            raise PermissionDenied("No tienes permiso para reagendar esta sesión.")
        if self.session.status != 'confirmed':
            messages.warning(request, 'Solo puedes reagendar sesiones confirmadas.')
            return redirect('tutor_dashboard')
        return super().dispatch(request, *args, **kwargs)

    def post(self, request, *args, **kwargs):
        session = self.session
        now = timezone.now()

        scheduled_dt = _make_aware_dt(session.scheduled_date, session.scheduled_time)
        cutoff = scheduled_dt - timedelta(minutes=10)

        if now >= cutoff:
            messages.error(request, 'Ya no puedes reagendar esta sesión — faltan menos de 10 minutos para su inicio.')
            return redirect('tutor_dashboard')

        current_month = now.month
        current_year = now.year

        if session.reschedule_count_month != current_month or session.reschedule_count_year != current_year:
            session.reschedule_count = 0
            session.reschedule_count_month = current_month
            session.reschedule_count_year = current_year

        if session.reschedule_count >= 3:
            messages.error(request, 'Has alcanzado el límite de 3 reagendamientos por mes para esta sesión.')
            return redirect('tutor_dashboard')

        new_date_str = request.POST.get('new_date', '').strip()
        new_time_str = request.POST.get('new_time', '').strip()

        try:
            new_date = datetime.strptime(new_date_str, '%Y-%m-%d').date()
            new_time = datetime.strptime(new_time_str, TIME_FORMAT).time()
        except ValueError:
            messages.error(request, 'Fecha u hora inválidas. Por favor intenta de nuevo.')
            return redirect('tutor_dashboard')

        new_dt = _make_aware_dt(new_date, new_time)

        if new_dt <= now:
            messages.error(request, 'El nuevo horario debe ser en el futuro.')
            return redirect('tutor_dashboard')

        active_block = AvailabilityBlock.objects.filter(
            tutor=session.tutor,
            end_date__gte=now.date(),
        ).first()

        if not active_block or not (active_block.start_date <= new_date <= active_block.end_date):
            messages.error(request, 'El nuevo horario debe estar dentro del bloque de disponibilidad activo del tutor.')
            return redirect('tutor_dashboard')

        # Free-form times can overlap another session without an identical start,
        # so compare full 2-hour windows; the previous day is included because a
        # late session can spill past midnight into the new window.
        new_end_dt = new_dt + timedelta(minutes=120)
        neighbors = ClassSession.objects.filter(
            tutor=session.tutor,
            status='confirmed',
            scheduled_date__in=[new_date - timedelta(days=1), new_date],
        ).exclude(pk=session.pk)
        for other in neighbors:
            other_start = _make_aware_dt(other.scheduled_date, other.scheduled_time)
            other_end = other_start + timedelta(minutes=other.duration)
            if new_dt < other_end and other_start < new_end_dt:
                messages.error(request, 'Ya tienes otra sesión confirmada que se cruza con ese horario. Por favor elige otro.')
                return redirect('tutor_dashboard')

        # This flow is free-form (not slot-based): detach and free the vacated slot
        previous_slot = session.availability_slot

        if not session.is_rescheduled:
            session.original_scheduled_date = session.scheduled_date
            session.original_scheduled_time = session.scheduled_time

        with transaction.atomic():
            session.scheduled_date = new_date
            session.scheduled_time = new_time
            session.availability_slot = None
            session.reschedule_count += 1
            session.reschedule_count_month = current_month
            session.reschedule_count_year = current_year
            session.is_rescheduled = True
            session.save(update_fields=[
                'scheduled_date', 'scheduled_time', 'availability_slot',
                'reschedule_count', 'reschedule_count_month', 'reschedule_count_year',
                'is_rescheduled', 'original_scheduled_date', 'original_scheduled_time',
                'updated_at'
            ])
            if previous_slot:
                previous_slot.is_booked = False
                previous_slot.save(update_fields=['is_booked'])

        admin_users = User.objects.filter(is_staff=True, is_active=True)
        reschedule_number = session.reschedule_count
        _send_reschedule_notifications(session, new_date, new_time, reschedule_number, admin_users)

        messages.success(
            request,
            f'Sesión reagendada para el {new_date.strftime(DATE_FORMAT)} a las {new_time.strftime(TIME_FORMAT)}.'
        )
        return redirect('tutor_dashboard')


class UpdateMeetingUrlView(TutorRequiredMixin, View):
    """Allow tutor to update meeting_url of a confirmed session."""

    # Fetch and validate session ownership before dispatching
    def dispatch(self, request, *args, **kwargs):
        self.session = get_object_or_404(ClassSession, id=self.kwargs['session_id'])
        if request.user != self.session.tutor:
            raise PermissionDenied("No puedes actualizar el enlace de esta sesion.")
        return super().dispatch(request, *args, **kwargs)

    def post(self, request, *args, **kwargs):
        session = self.session
        if session.status != 'confirmed':
            messages.warning(request, 'Solo puedes actualizar el enlace de sesiones confirmadas.')
            return redirect('tutor_dashboard')
        meeting_url = request.POST.get('meeting_url', '').strip()
        if meeting_url:
            try:
                validate_google_meet_url(meeting_url)
            except ValidationError as e:
                messages.error(request, e.messages[0])
                return redirect('tutor_dashboard')
            session.meeting_url = meeting_url
            session.save()
            messages.success(request, 'Enlace de reunión actualizado.')
        else:
            messages.warning(request, 'El enlace no puede estar vacío.')
        return redirect('tutor_dashboard')


class MeetingRoomView(LoginRequiredMixin, UserPassesTestMixin, TemplateView):
    """
    View for accessing the meeting room for a session.
    Uses SessionService for meeting start logic.
    """
    template_name = 'core/meeting_room.html'
    
    def test_func(self):
        """User must be either tutor or client associated with the session"""
        self.session = get_object_or_404(ClassSession, id=self.kwargs['session_id'])
        user = self.request.user
        return user == self.session.tutor or user == self.session.client
    
    def dispatch(self, request, *args, **kwargs):
        """Validate session status"""
        self.session = get_object_or_404(ClassSession, id=kwargs['session_id'])
        if self.session.status != 'confirmed':
            messages.warning(request, 'Esta sesión aún no ha sido confirmada.')
            return redirect(self.get_success_url())
        return super().dispatch(request, *args, **kwargs)
    
    def get_success_url(self):
        """Redirect to appropriate dashboard"""
        if getattr(self.request.user, 'user_type', '') == 'tutor':
            return reverse('tutor_dashboard')
        else:
            return reverse('client_dashboard')
    
    def get_context_data(self, **kwargs):
        """Get context data and start meeting if tutor"""
        context = super().get_context_data(**kwargs)
        
        user = self.request.user
        is_host = user == self.session.tutor
        
        # Start meeting if tutor is accessing
        if is_host and not self.session.meeting_started:
            success, session, error = academic_services.start_meeting(self.session, user)
            if success:
                self.session = session  # Update session with meeting_started=True
        
        # Pass only non-expired materials
        resource_cutoff = PlatformConfig.get_resource_cutoff()
        active_materials = SessionMaterial.objects.filter(
            session=self.session,
            created_at__gte=resource_cutoff,
        )
        
        context.update({
            'session': self.session,
            'is_host': is_host,
            'active_materials': active_materials,
        })
        
        return context


class StudentRescheduleSessionView(LoginRequiredMixin, UserPassesTestMixin, View):
    """
    Allows a student to reschedule a confirmed session once, choosing
    a new date/time from the tutor's published availability slots.
    Only one reschedule per session per student is allowed.
    """

    def test_func(self):
        return self.request.user.user_type == 'client'

    def dispatch(self, request, *args, **kwargs):
        self.session = get_object_or_404(ClassSession, id=kwargs['session_id'])
        if request.user != self.session.client:
            raise PermissionDenied
        if self.session.status != 'confirmed':
            messages.warning(request, 'Solo puedes reagendar sesiones confirmadas.')
            return redirect('client_dashboard')
        return super().dispatch(request, *args, **kwargs)

    def post(self, request, *args, **kwargs):

        session = self.session
        now = timezone.now()

        # One reschedule per session per student
        if session.student_reschedule_used:
            messages.error(request, 'Ya has usado tu reagendamiento para esta sesión.')
            return redirect('client_dashboard')

        # Cannot reschedule within 10 minutes of session start
        scheduled_dt = _make_aware_dt(session.scheduled_date, session.scheduled_time)
        if now >= scheduled_dt - timedelta(minutes=10):
            messages.error(request, 'Ya no puedes reagendar esta sesión — faltan menos de 10 minutos para su inicio.')
            return redirect('client_dashboard')

        # Read selected slot from POST
        slot_id = request.POST.get('slot_id', '').strip()

        if not slot_id:
            messages.error(request, 'Debes seleccionar un horario disponible.')
            return redirect('client_dashboard')

        slot = get_object_or_404(AvailabilitySlot, pk=slot_id, block__tutor=session.tutor)

        # Reject expired slots (past time on today)
        now_time = timezone.localtime().time()
        today = timezone.localdate()
        if slot.slot_date == today and slot.start_time < now_time:
            messages.error(request, 'El horario seleccionado ya ha caducado. Por favor elige otro.')
            return redirect('client_dashboard')

        ok, error_msg, _ = validate_session_against_availability(
            tutor=session.tutor,
            session_date=slot.slot_date,
            session_time=slot.start_time,
            duration_minutes=slot.duration_minutes,
        )
        if not ok:
            messages.error(request, error_msg)
            return redirect('client_dashboard')

        new_date = slot.slot_date

        # The slot being vacated; None if a tutor free-form reschedule already detached it
        previous_slot = session.availability_slot

        # Save original date/time if not already rescheduled by tutor
        if not session.is_rescheduled:
            session.original_scheduled_date = session.scheduled_date
            session.original_scheduled_time = session.scheduled_time

        # Apply reschedule
        with transaction.atomic():
            session.scheduled_date = new_date
            session.scheduled_time = slot.start_time
            session.availability_slot = slot
            session.is_rescheduled = True
            session.student_reschedule_used = True
            session.save(update_fields=[
                'scheduled_date', 'scheduled_time', 'availability_slot',
                'is_rescheduled', 'student_reschedule_used',
                'original_scheduled_date', 'original_scheduled_time'
            ])
            if previous_slot and previous_slot.pk != slot.pk:
                previous_slot.is_booked = False
                previous_slot.save(update_fields=['is_booked'])
            slot.is_booked = True
            slot.save(update_fields=['is_booked'])

        # Notify tutor
        Notification.objects.create(
            recipient=session.tutor,
            message=(
                f'📅 {session.client.name} ha reagendado su sesión de '
                f'{session.subject_ref.name if session.subject_ref else "Sin materia"} '
                f'para el {new_date.strftime(DATE_FORMAT)} a las {slot.start_time.strftime(TIME_FORMAT)}.'
            )
        )

        messages.success(
            request,
            f'Sesión reagendada para el {new_date.strftime(DATE_FORMAT)} a las {slot.start_time.strftime(TIME_FORMAT)}.'
        )
        return redirect('client_dashboard')


def institution_search_api(request):
    """API endpoint para búsqueda de instituciones vía autocomplete."""
    q = request.GET.get('q', '').strip()
    if len(q) < 2:
        return JsonResponse({'results': []})
    institutions = Institution.objects.filter(
        name__icontains=q,
        active=True
    ).values('id', 'name', 'type', 'city', 'province')[:10]
    return JsonResponse({'results': list(institutions)})


class TutorSessionHistoryView(TutorRequiredMixin, TemplateView):
    template_name = 'core/tutor_session_history.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        config = PlatformConfig.get_config()
        archive_cutoff = timezone.now() - timedelta(
            days=config.session_archive_days
        )

        # Auto-archive old completed sessions
        ClassSession.objects.filter(
            tutor=self.request.user,
            status='completed',
            is_archived=False,
            updated_at__lt=archive_cutoff
        ).update(is_archived=True, archived_at=timezone.now())

        resource_cutoff = PlatformConfig.get_resource_cutoff()
        completed = ClassSession.objects.filter(
            tutor=self.request.user,
            is_archived=False
        ).filter(
            Q(status='completed') | Q(resources_sent_at__isnull=False)
        ).select_related('client').prefetch_related(
            Prefetch(
                'materials',
                queryset=SessionMaterial.objects.filter(
                    created_at__gte=resource_cutoff
                ),
            ),
            'simulators',
        ).order_by('-scheduled_date')

        # Simulators pending tutor review (AUDITED + EDITING + legacy pending_approval)
        pending_simulators = Simulator.objects.filter(
            tutor=self.request.user,
            status__in=['pending_approval', 'audited', 'editing']
        ).select_related('student', 'session').order_by('-created_at')

        active_sessions = []
        historial_sessions = []

        # Annotate simulator status per completed session
        for session in completed:
            session.pending_sim = session.simulators.filter(
                status__in=['pending_approval', 'audited', 'editing']
            ).first()
            session.approved_sim = session.simulators.filter(
                status='approved'
            ).first()
            session.draft_sim = session.simulators.filter(
                status='draft'
            ).first()
            session.has_any_sim = session.simulators.exists()
            session.has_successful_sim = session.simulators.filter(
                status__in=['rejected', 'closed'],
                generation_status='done'
            ).exists()
            session.generating_sim = session.simulators.filter(
                generation_status='generating'
            ).first()
            session.sim_generating = session.generating_sim is not None
            # Student booking attachments default to pdf_material too, so the
            # delivery checklist must only count the tutor's own uploads.
            session.has_pdf = session.materials.filter(
                material_type='pdf_material', uploaded_by=session.tutor
            ).exists()
            session.video_material = session.materials.filter(
                material_type='video_url', uploaded_by=session.tutor
            ).first()
            session.resource_material = session.materials.filter(
                material_type='resource_url', uploaded_by=session.tutor
            ).first()
            session.pdf_materials = session.materials.filter(
                material_type='pdf_material', uploaded_by=session.tutor
            )
            session.pdf_count = session.pdf_materials.count()
            session.commission_ready = session.has_commission_ready
            session.has_report = session.has_report_from('tutor')
            session.is_historial = (
                session.resources_sent_at is not None
                and session.commission_auto_released_at is not None
            )
            if session.is_historial:
                historial_sessions.append(session)
            else:
                active_sessions.append(session)

        context['active_sessions'] = active_sessions
        context['historial_sessions'] = historial_sessions
        context['completed_sessions'] = completed
        context['pending_simulators'] = pending_simulators
        context['archive_days'] = config.session_archive_days
        context['ai_proxy_public_url'] = settings.AI_PROXY_PUBLIC_URL
        context['tutor_report_reason_choices'] = Report.TUTOR_REPORT_REASON_CHOICES
        return context


class SessionUrlUpdateView(TutorRequiredMixin, View):
    """
    FORM A — Guarda/actualiza las URLs de video y recurso de una sesión.
    Crea registros SessionMaterial con material_type VIDEO_URL o RESOURCE_URL.
    """
    def post(self, request, session_id):
        self.session = get_object_or_404(
            ClassSession,
            pk=session_id,
            tutor=request.user,
            status='completed'
        )
        video_url = request.POST.get('video_url', '').strip()
        resource_url = request.POST.get('resource_url', '').strip()

        if not video_url:
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return JsonResponse({'ok': False, 'error': 'La URL del video es obligatoria.'})
            messages.error(request, 'La URL del video es obligatoria.')
            return redirect('tutor_session_history')

        now = timezone.now()
        config = PlatformConfig.get_config()

        # Guardar video_url en ClassSession (legacy) + SessionMaterial
        self.session.recording_url = video_url
        self.session.video_uploaded_at = now
        self.session.video_expires_at = now + timedelta(days=config.video_retention_days)
        self.session.save(update_fields=[
            'recording_url', 'video_uploaded_at', 'video_expires_at'
        ])

        # Crear o actualizar VIDEO_URL material
        SessionMaterial.objects.update_or_create(
            session=self.session,
            material_type=SessionMaterial.MaterialType.VIDEO_URL,
            defaults={
                'url': video_url,
                'type': 'url',
                'uploaded_by': request.user,
            }
        )

        # Crear o actualizar RESOURCE_URL material si se proporcionó
        if resource_url:
            SessionMaterial.objects.update_or_create(
                session=self.session,
                material_type=SessionMaterial.MaterialType.RESOURCE_URL,
                defaults={
                    'url': resource_url,
                    'type': 'url',
                    'uploaded_by': request.user,
                }
            )
        else:
            # Si el tutor borró el resource_url, eliminar el registro si existe
            SessionMaterial.objects.filter(
                session=self.session,
                material_type=SessionMaterial.MaterialType.RESOURCE_URL
            ).delete()

        Notification.objects.create(
            recipient=self.session.client,
            message=(
                f'Tu tutor {self.session.tutor.name} subió el video de la sesión '
                f'"{self.session.subject_ref.name if self.session.subject_ref else "Sin materia"}". '
                f'Disponible para descarga durante {config.video_retention_days} días.'
            )
        )

        _safe_auto_release(self.session, 'SessionUrlUpdateView')

        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return JsonResponse({'ok': True, 'video_url': video_url, 'resource_url': resource_url or ''})
        messages.success(request, 'URLs guardadas correctamente.')
        return redirect('tutor_session_history')


class SessionMaterialUploadView(TutorRequiredMixin, View):
    """
    FORM B — Sube materiales PDF a una sesión.
    Máximo 5 archivos, máximo 10 páginas por PDF.
    """
    def post(self, request, session_id):
        self.session = get_object_or_404(
            ClassSession,
            pk=session_id,
            tutor=request.user,
            status='completed'
        )
        import pdfplumber  # heavy PDF-parsing lib — lazy import

        config = PlatformConfig.get_config()
        uploaded_files = request.FILES.getlist('material_files')
        existing_count = SessionMaterial.objects.filter(
            session=self.session,
            material_type=SessionMaterial.MaterialType.PDF_MATERIAL
        ).count()
        MAX_MATERIALS = 5
        slots_available = MAX_MATERIALS - existing_count
        allowed_all = [f'.{e.strip()}' for e in config.allowed_file_types.split(',')]

        files_saved = 0
        for material_file in uploaded_files[:slots_available]:
            ext = os.path.splitext(material_file.name)[1].lower()

            if ext not in allowed_all:
                messages.error(request, f'{material_file.name}: formato no permitido.')
                continue

            max_bytes = config.max_file_size_mb * 1024 * 1024
            if material_file.size > max_bytes:
                messages.error(request, f'{material_file.name}: supera el límite de {config.max_file_size_mb}MB.')
                continue

            if ext == '.pdf':
                try:
                    material_file.seek(0)
                    with pdfplumber.open(material_file) as pdf:
                        page_count = len(pdf.pages)
                    if page_count > 10:
                        messages.error(request, f'{material_file.name}: tiene {page_count} páginas. Máximo: 10.')
                        material_file.seek(0)
                        continue
                    material_file.seek(0)
                except Exception:
                    material_file.seek(0)

            material_file.name = sanitize_filename(material_file.name)
            material = SessionMaterial.objects.create(
                session=self.session,
                type='file',
                material_type=SessionMaterial.MaterialType.PDF_MATERIAL,
                file=material_file,
                filename=material_file.name,
                uploaded_by=request.user
            )
            _maybe_extract_pdf_text(material)
            files_saved += 1

        if files_saved > 0:
            messages.success(request, f'{files_saved} archivo(s) agregado(s).')
            _safe_auto_release(self.session, 'SessionMaterialUploadView')

        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            remaining = SessionMaterial.objects.filter(
                session=self.session,
                material_type=SessionMaterial.MaterialType.PDF_MATERIAL
            ).count()
            return JsonResponse({'ok': True, 'saved': files_saved, 'remaining': remaining})
        return redirect('tutor_session_history')


class SessionMaterialDeleteView(TutorRequiredMixin, View):
    """
    Elimina un material PDF individual de una sesión.
    Borra el archivo de S3 y el registro en DB. Retorna JSON con contador actualizado.
    """
    def post(self, request, material_pk):
        material = get_object_or_404(
            SessionMaterial,
            pk=material_pk,
            session__tutor=request.user,
            material_type=SessionMaterial.MaterialType.PDF_MATERIAL
        )
        session = material.session
        if material.file:
            material.file.delete(save=False)
        material.delete()
        remaining = SessionMaterial.objects.filter(
            session=session,
            material_type=SessionMaterial.MaterialType.PDF_MATERIAL
        ).count()
        return JsonResponse({'ok': True, 'remaining': remaining})



class RateSessionView(LoginRequiredMixin, UserPassesTestMixin, View):
    """
    Both tutor and student can rate a completed session.
    One rating per user per session — cannot re-rate.
    """

    def test_func(self):
        self.session = get_object_or_404(ClassSession, pk=self.kwargs['session_id'])
        # status='completed' only gates the tutor's resource/commission flow. Rating
        # is also allowed once a confirmed session's 2h window has elapsed — the same
        # visually-completed condition the client dashboard uses to render this form.
        scheduled_dt = _make_aware_dt(self.session.scheduled_date, self.session.scheduled_time)
        visually_completed = (self.session.status == 'confirmed'
                              and scheduled_dt + timedelta(hours=2) < timezone.now())
        if not (self.session.status == 'completed' or visually_completed):
            return False
        user = self.request.user
        return (
            user == self.session.tutor or
            user == self.session.client
        )

    def post(self, request, session_id):
        rating_str = request.POST.get('rating', '')
        comment = request.POST.get('comment', '').strip()

        try:
            rating = int(rating_str)
            if rating < 1 or rating > 5:
                raise ValueError
        except (ValueError, TypeError):
            messages.error(request, 'Calificación inválida. Selecciona entre 1 y 5 estrellas.')
            return redirect(self.get_redirect_url())

        now = timezone.now()

        if request.user == self.session.client:
            if self.session.student_rating is not None:
                messages.warning(request, 'Ya calificaste esta sesión.')
                return redirect(self.get_redirect_url())
            self.session.student_rating = rating
            self.session.student_rating_comment = comment
            self.session.student_rated_at = now
            self.session.save(update_fields=[
                'student_rating', 'student_rating_comment',
                'student_rated_at'
            ])
            messages.success(request,
                f'Calificaste la sesión con {rating} ★.')

        elif request.user == self.session.tutor:
            if self.session.tutor_rating is not None:
                messages.warning(request, 'Ya calificaste esta sesión.')
                return redirect(self.get_redirect_url())
            self.session.tutor_rating = rating
            self.session.tutor_rating_comment = comment
            self.session.tutor_rated_at = now
            self.session.save(update_fields=[
                'tutor_rating', 'tutor_rating_comment',
                'tutor_rated_at'
            ])
            messages.success(request,
                f'Calificaste al estudiante con {rating} ★.')

        return redirect(self.get_redirect_url())

    def get_redirect_url(self):
        if self.request.user.user_type == 'tutor':
            return reverse('tutor_session_history')
        return reverse('client_dashboard')

    def get(self, request, session_id):
        return redirect(self.get_redirect_url())


class SendResourcesToStudentView(TutorRequiredMixin, View):
    """
    Envía video+PDFs+simulacro al estudiante de forma conjunta.
    Solo habilitado cuando session.has_commission_ready es True.
    Por ahora, el único efecto observable es habilitar la
    visibilidad del simulacro aprobado para el estudiante.
    """
    def post(self, request, pk):
        session = get_object_or_404(
            ClassSession,
            pk=pk,
            tutor=request.user,
            status='completed'
        )
        if not session.has_commission_ready:
            messages.error(
                request,
                'Aún faltan requisitos: video URL, al menos 1 PDF, '
                'y el simulacro debe estar aprobado.'
            )
            return redirect('tutor_session_history')

        if session.resources_sent:
            messages.info(request, 'Los recursos ya fueron enviados anteriormente.')
            return redirect('tutor_session_history')

        session.resources_sent_at = timezone.now()
        session.save(update_fields=['resources_sent_at'])

        approved_sim = session.simulators.filter(status='approved').first()
        if approved_sim:
            Notification.objects.create(
                recipient=approved_sim.student,
                message=(
                    f'Tu tutor {session.tutor.name} envió el simulacro '
                    f'"{approved_sim.title}" y los recursos de tu sesión. '
                    f'¡Ya puedes hacerlo!'
                )
            )

        messages.success(request, 'Recursos y simulacro enviados al estudiante.')
        return redirect('tutor_session_history')