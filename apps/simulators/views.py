import json
import logging
import random
from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import JsonResponse, HttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views import View
from django.views.decorators.csrf import csrf_exempt
from django.views.generic import TemplateView

from apps.accounts.mixins.roles import ClientRequiredMixin, TutorRequiredMixin
from apps.accounts.models import Notification
from apps.academicTutoring.models import ClassSession, PlatformConfig, SessionMaterial
from apps.simulators.models import QUESTION_IMAGE_FIELDS, Simulator, SimulatorQuestion, SimulatorAttempt, SimulatorResponse

from .forms import SimulatorAttemptForm
from .ai_generator import (
    generate_reinforcement_simulator,
    dispatch_simulator_generation, build_audit_prompts,
    parse_audit_response, post_generation_job, validate_questions, TARGET_QUESTIONS,
)

logger = logging.getLogger(__name__)

ACTIVE_SIMULATOR_STATUSES = ['pending', 'audited', 'editing', 'approved']


def check_session_materials_complete(session):
    """
    Verifica si la sesión tiene los 3 materiales requeridos
    para habilitar la creación de simuladores (IA o manual):
    video_url, al menos 1 pdf_material, resource_url.

    Returns:
        (is_complete: bool, missing: list[str])
    """
    # Student booking attachments default to pdf_material; only the tutor's
    # own uploads satisfy the simulator-creation requirements.
    has_video = session.materials.filter(material_type='video_url', uploaded_by=session.tutor).exclude(url__isnull=True).exclude(url='').exists()
    has_resource = session.materials.filter(material_type='resource_url', uploaded_by=session.tutor).exclude(url__isnull=True).exclude(url='').exists()
    has_pdf = session.materials.filter(material_type='pdf_material', uploaded_by=session.tutor).exists()

    missing = []
    if not has_video:
        missing.append('el video URL de la sesión')
    if not has_pdf:
        missing.append('al menos un PDF')
    if not has_resource:
        missing.append('el link de recurso extra')

    return (len(missing) == 0, missing)


def has_active_simulator(session):
    """
    True si la sesión ya tiene un simulador en un estado posterior a draft.
    Un draft nunca bloquea: se reutiliza. Cualquier otro estado activo sí,
    para no crear un segundo simulador junto a uno ya en curso o aprobado.
    """
    return session.simulators.filter(status__in=ACTIVE_SIMULATOR_STATUSES).exists()


def apply_question_image_deletions(question, request):
    """
    Elimina del almacenamiento las imágenes marcadas en delete_images
    y limpia los campos correspondientes de la pregunta (sin guardarla).

    A new upload for a slot supersedes a deletion marker for that same slot:
    callers assign request.FILES before calling this, so honouring the marker
    would discard the file the user just uploaded.

    Returns:
        list[str]: nombres de los campos de imagen afectados.
    """
    deleted = []
    for field_name in request.POST.getlist('delete_images'):
        if field_name in QUESTION_IMAGE_FIELDS and field_name not in request.FILES:
            current = getattr(question, field_name, None)
            if current:
                current.delete(save=False)
            setattr(question, field_name, None)
            deleted.append(field_name)
    return deleted


def notify_student_and_release_commission(simulator, action_label, log_context):
    """
    Notifica al estudiante que su simulacro ya está disponible e intenta
    liberar la comisión de la sesión, sin interrumpir el flujo si falla.
    """
    Notification.objects.create(
        recipient=simulator.student,
        message=f'Tu simulacro "{simulator.title}" fue {action_label} por {simulator.tutor.name}. ¡Ya puedes hacerlo!')
    try:
        simulator.session.try_auto_release_commission()
    except Exception:
        logger.exception(f'auto-release after {log_context} for session {simulator.session_id}')


def _validate_question_data(request):
    data = {
        'statement': request.POST.get('statement', '').strip(),
        'option_a': request.POST.get('option_a', '').strip(),
        'option_b': request.POST.get('option_b', '').strip(),
        'option_c': request.POST.get('option_c', '').strip(),
        'option_d': request.POST.get('option_d', '').strip(),
        'correct_option': request.POST.get('correct_option', '').strip().upper(),
        'explanation': request.POST.get('explanation', '').strip(),
        'difficulty': request.POST.get('difficulty', 'medium').strip(),
        'topic_tag': request.POST.get('topic_tag', '').strip(),
        'image': request.FILES.get('image'),
    }
    errors = []
    if not data['statement']:
        errors.append('El enunciado es obligatorio.')
    if not all([data['option_a'], data['option_b'], data['option_c'], data['option_d']]):
        errors.append('Las cuatro opciones son obligatorias.')
    if data['correct_option'] not in ('A', 'B', 'C', 'D'):
        errors.append('La opción correcta debe ser A, B, C o D.')
    if data['difficulty'] not in ('low', 'medium', 'high'):
        errors.append('Dificultad inválida.')
    if not data['topic_tag']:
        errors.append('El tema (topic_tag) es obligatorio.')
    if not data['explanation']:
        errors.append('La explicación es obligatoria.')
    return data, errors


def _create_question(simulator, data, **extra):
    last_order = SimulatorQuestion.objects.filter(simulator=simulator).order_by('-order').values_list('order', flat=True).first() or 0
    return SimulatorQuestion.objects.create(simulator=simulator, order=last_order + 1, statement=data['statement'], option_a=data['option_a'], option_b=data['option_b'], option_c=data['option_c'], option_d=data['option_d'], correct_option=data['correct_option'], explanation=data['explanation'], difficulty=data['difficulty'], topic_tag=data['topic_tag'], image=data.get('image'), is_active=True, **extra)


class StudentSimulatorObjectsMixin:
    """
    Resuelve self.simulator (y self.attempt cuando la URL trae attempt_pk)
    del estudiante autenticado antes de despachar la vista.

    `simulator_filters` permite endurecer el lookup por vista;
    `check_attempt_state` es un hook para validar el estado del intento
    y abortar retornando una respuesta.
    """
    simulator_filters = {'status': 'approved'}

    def dispatch(self, request, *args, **kwargs):
        self.simulator = get_object_or_404(
            Simulator, pk=self.kwargs['pk'], student=request.user, **self.simulator_filters)
        if 'attempt_pk' in self.kwargs:
            self.attempt = get_object_or_404(
                SimulatorAttempt, pk=self.kwargs['attempt_pk'], simulator=self.simulator, student=request.user)
            response = self.check_attempt_state(request)
            if response is not None:
                return response
        return super().dispatch(request, *args, **kwargs)

    def check_attempt_state(self, request):
        return None


class SimulatorListView(ClientRequiredMixin, TemplateView):
    template_name = 'simulators/list.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        # Fetch all approved, non-expired diagnostic simulators with related data
        config = PlatformConfig.get_config()
        max_age = timedelta(days=config.resource_lifecycle_days)
        cutoff = timezone.now() - max_age

        diagnostics = Simulator.objects.filter(
            student=self.request.user, status='approved', simulator_type='diagnostic',
            session__resources_sent_at__isnull=False, created_at__gte=cutoff,
        ).select_related('session', 'tutor', 'subject_ref').order_by('subject_ref__name', 'session__scheduled_date')

        user = self.request.user
        for sim in diagnostics:
            sim.attempt_count = sim.attempts.filter(student=user).count()
            sim.can_attempt = sim.student_can_attempt
            sim.last_attempt = sim.attempts.filter(student=user).order_by('-started_at').first()
            sim.reinforcement = sim.reinforcements.filter(status='approved', created_at__gte=cutoff).first()
            if sim.reinforcement:
                reinf = sim.reinforcement
                reinf.attempt_count = reinf.attempts.filter(student=user).count()
                reinf.can_attempt = reinf.student_can_attempt
                reinf.last_attempt = reinf.attempts.filter(student=user).order_by('-started_at').first()

        # Group by subject → session
        subjects_map = {}
        for sim in diagnostics:
            subj = sim.subject_ref
            subj_name = subj.name if subj else 'Sin materia'
            if subj_name not in subjects_map:
                subjects_map[subj_name] = {'name': subj_name, 'sessions_map': {}}
            sess_key = (sim.session_id, sim.tutor_id)
            if sess_key not in subjects_map[subj_name]['sessions_map']:
                subjects_map[subj_name]['sessions_map'][sess_key] = {
                    'session': sim.session, 'tutor': sim.tutor, 'diagnostics': []}
            subjects_map[subj_name]['sessions_map'][sess_key]['diagnostics'].append(sim)

        # Fetch non-expired materials for all sessions in batch
        all_session_ids = set()
        for subj in subjects_map.values():
            for sess_key in subj['sessions_map']:
                # sess_key is (session_id, tutor_id)
                all_session_ids.add(sess_key[0])

        materials_by_session = {}
        if all_session_ids:
            mats = SessionMaterial.objects.filter(
                session_id__in=all_session_ids, created_at__gte=cutoff).select_related('session')
            for mat in mats:
                sid = mat.session_id
                if sid not in materials_by_session:
                    materials_by_session[sid] = []
                materials_by_session[sid].append(mat)

        # Flatten to list of subjects with list of sessions
        subjects_data = []
        for subj_name in sorted(subjects_map.keys()):
            subj = subjects_map[subj_name]
            sessions_list = []
            for sess_entry in subj['sessions_map'].values():
                sess_entry['materials'] = materials_by_session.get(sess_entry['session'].id, [])
                sessions_list.append(sess_entry)
            subjects_data.append({'name': subj_name, 'sessions': sessions_list})

        context['subjects_data'] = subjects_data
        context['page_title'] = 'Mis Simuladores'
        return context


class SimulatorDetailView(StudentSimulatorObjectsMixin, ClientRequiredMixin, TemplateView):
    template_name = 'simulators/detail.html'
    simulator_filters = {'status': 'approved', 'session__resources_sent_at__isnull': False}

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        attempts = SimulatorAttempt.objects.filter(simulator=self.simulator, student=self.request.user).order_by('-started_at')

        # Annotate each attempt with has_weak_topics flag
        for attempt in attempts:
            attempt.has_weak_topics = bool(attempt.weak_topics) if attempt.status == 'completed' else False

        context['simulator'] = self.simulator
        context['questions'] = self.simulator.questions.filter(is_active=True).order_by('order')
        context['attempts'] = attempts
        context['can_attempt'] = self.simulator.student_can_attempt
        context['attempts_remaining'] = None  # intentos ilimitados
        return context


class SimulatorStartView(StudentSimulatorObjectsMixin, ClientRequiredMixin, View):
    simulator_filters = {'status': 'approved', 'session__resources_sent_at__isnull': False}

    def post(self, request, *args, **kwargs):
        questions = list(self.simulator.questions.filter(is_active=True).values_list('pk', flat=True))
        shuffled_pks = random.sample(questions, len(questions))

        letters = ['A', 'B', 'C', 'D']
        option_map = {}
        for pk in shuffled_pks:
            shuffled = letters[:]
            random.shuffle(shuffled)
            option_map[str(pk)] = {visible: real for visible, real in zip(letters, shuffled)}

        last_attempt = SimulatorAttempt.objects.filter(
            simulator=self.simulator, student=request.user).order_by('-attempt_number').first()

        if last_attempt and last_attempt.status == 'in_progress':
            # Si el intento legacy no tiene order/map, poblarlos ahora
            if not last_attempt.question_order or not last_attempt.option_map:
                last_attempt.question_order = shuffled_pks
                last_attempt.option_map = option_map
                last_attempt.save(update_fields=['question_order', 'option_map'])
            messages.info(request, 'Continuando intento en progreso.')
            return redirect('simulators:attempt', pk=self.simulator.pk, attempt_pk=last_attempt.pk)

        # Each retry creates its own row so the attempt history is preserved
        attempt = SimulatorAttempt.objects.create(
            simulator=self.simulator, student=request.user,
            attempt_number=last_attempt.attempt_number + 1 if last_attempt else 1,
            status='in_progress', question_order=shuffled_pks, option_map=option_map)
        if last_attempt:
            messages.info(request, 'Simulacro reiniciado.')

        return redirect('simulators:attempt', pk=self.simulator.pk, attempt_pk=attempt.pk)

    def get(self, request, *args, **kwargs):
        return redirect('simulators:detail', pk=self.kwargs['pk'])


class SimulatorAttemptView(StudentSimulatorObjectsMixin, ClientRequiredMixin, TemplateView):
    template_name = 'simulators/attempt.html'

    def check_attempt_state(self, request):
        if self.attempt.status != 'in_progress':
            return redirect('simulators:results', pk=self.kwargs['pk'], attempt_pk=self.kwargs['attempt_pk'])
        return None

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        # Orden aleatorio persistido en el intento
        question_order = self.attempt.question_order
        option_map = self.attempt.option_map

        if question_order:
            pk_to_q = {q.pk: q for q in self.simulator.questions.filter(is_active=True)}
            questions = [pk_to_q[pk] for pk in question_order if pk in pk_to_q]
        else:
            questions = list(self.simulator.questions.filter(is_active=True).order_by('order'))

        form = SimulatorAttemptForm(questions=questions)

        # Respuestas previas guardadas — letra REAL → convertir a letra VISIBLE para pre-selección
        existing_responses = SimulatorResponse.objects.filter(attempt=self.attempt).values('question_id', 'selected_option')

        # Invertir option_map para real→visible: dado pk y letra real, obtener letra visible
        saved_answers = {}
        for r in existing_responses:
            qid = str(r['question_id'])
            real_letter = r['selected_option']
            if not real_letter:
                continue
            q_map = option_map.get(qid, {})
            # q_map: {visible: real} — invertir para buscar por real
            real_to_visible = {v: k for k, v in q_map.items()}
            visible_letter = real_to_visible.get(real_letter, real_letter)
            saved_answers[qid] = visible_letter

        context['simulator'] = self.simulator
        context['attempt'] = self.attempt
        context['questions'] = questions
        context['option_map_json'] = json.dumps(option_map)
        context['form'] = form
        context['total_questions'] = len(questions)
        context['time_limit'] = self.simulator.time_limit_per_question
        context['saved_answers_json'] = json.dumps(saved_answers)
        return context


class SimulatorSubmitView(StudentSimulatorObjectsMixin, ClientRequiredMixin, View):

    def post(self, request, *args, **kwargs):
        if self.attempt.status != 'in_progress':
            messages.warning(request, 'Este intento ya fue completado.')
            return redirect('simulators:results', pk=self.simulator.pk, attempt_pk=self.attempt.pk)

        questions = self.simulator.questions.filter(is_active=True).order_by('order')
        form = SimulatorAttemptForm(questions=questions, data=request.POST)

        if not form.is_valid():
            messages.error(request, 'Error al procesar respuestas.')
            return redirect('simulators:attempt', pk=self.simulator.pk, attempt_pk=self.attempt.pk)

        answers = form.get_answers()

        # Todas las respuestas son obligatorias: rechazar el envío si falta alguna
        unanswered = [q for q in questions if not answers.get(q.id)]
        if unanswered:
            messages.error(request, 'Debes responder todas las preguntas antes de entregar. '
                           f'Faltan {len(unanswered)} pregunta(s) sin responder.')
            return redirect('simulators:attempt', pk=self.simulator.pk, attempt_pk=self.attempt.pk)

        now = timezone.now()
        total_seconds = int((now - self.attempt.started_at).total_seconds())

        option_map = self.attempt.option_map
        for question in questions:
            visible_selected = answers.get(question.id)
            # Convertir letra visible a letra real
            real_selected = visible_selected
            if visible_selected:
                q_map = option_map.get(str(question.id), {})
                real_selected = q_map.get(visible_selected, visible_selected)
            SimulatorResponse.objects.update_or_create(
                attempt=self.attempt, question_id=question.id,
                defaults={'selected_option': real_selected, 'time_spent_seconds': 0})

        self.attempt.total_time_seconds = total_seconds
        self.attempt.status = 'completed'
        self.attempt.finished_at = now
        self.attempt.save(update_fields=['total_time_seconds', 'status', 'finished_at'])

        self.attempt.calculate_score()

        # Un refuerzo completado con 100% de aciertos ya cumplió su propósito: se elimina
        if (self.simulator.simulator_type == 'reinforcement' and self.attempt.score >= 100.0):
            # Mark the diagnostic attempt that earned this reinforcement before
            # the row (and with it the audit_result linkage) is deleted.
            source_pk = (self.simulator.audit_result or {}).get('source_attempt')
            if source_pk:
                SimulatorAttempt.objects.filter(
                    pk=source_pk, simulator=self.simulator.parent_simulator).update(reinforcement_resolved_at=timezone.now())
            self.simulator.delete()
            messages.success(request, '¡Felicidades! Completaste el refuerzo con 100% de aciertos. '
                             'El refuerzo se ha eliminado — ya no lo necesitas.')
            return redirect('simulators:list')

        messages.success(request, f'Simulacro completado. Puntaje: {self.attempt.score:.1f}%')
        return redirect('simulators:results', pk=self.simulator.pk, attempt_pk=self.attempt.pk)

    def get(self, request, *args, **kwargs):
        return redirect('simulators:attempt', pk=self.kwargs['pk'], attempt_pk=self.kwargs['attempt_pk'])


class SimulatorResultsView(StudentSimulatorObjectsMixin, ClientRequiredMixin, TemplateView):
    template_name = 'simulators/results.html'

    def check_attempt_state(self, request):
        if self.attempt.status != 'completed':
            raise PermissionDenied("Este intento aún no está completado.")
        return None

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        responses = self.attempt.responses.select_related('question').order_by('question__order')

        result_rows = []
        for resp in responses:
            result_rows.append({
                'question': resp.question, 'selected': resp.selected_option,
                'correct': resp.question.correct_option, 'is_correct': resp.is_correct,
                'explanation': resp.question.explanation})

        context['simulator'] = self.simulator
        context['attempt'] = self.attempt
        context['result_rows'] = result_rows
        context['weak_topics'] = self.attempt.weak_topics
        context['can_retry'] = self.simulator.student_can_attempt
        context['performance_by_topic'] = self.attempt.performance_by_topic
        return context


# ═══════════════════════════════════════════════════════════════
# RUTA 1: GENERACIÓN IA MEJORADA
# ═══════════════════════════════════════════════════════════════

class SimulatorGenerateView(TutorRequiredMixin, View):
    """
    Tutor triggers AI generation of a simulator from session materials.
    Soporta context_reset, instructions, y opciones de PDF.
    """

    def post(self, request, session_pk):
        session = get_object_or_404(ClassSession, pk=session_pk, tutor=request.user, status='completed')

        # Verificar que existan los 3 materiales requeridos
        is_complete, missing = check_session_materials_complete(session)
        if not is_complete:
            messages.error(request, 'Para generar el simulacro primero debes completar: ' + ', '.join(missing) + '.')
            return redirect('tutor_session_history')

        pdf_materials = SessionMaterial.objects.filter(session=session, material_type=SessionMaterial.MaterialType.PDF_MATERIAL)

        # Leer instrucciones del tutor (nuevo campo específico)
        instructions = request.POST.get('instructions', '').strip()
        if instructions:
            session.tutor_ai_context = instructions
            session.save(update_fields=['tutor_ai_context'])

        # Determinar si es regeneración con context_reset
        # Si hay un simulador rechazado en esta sesión, forzar context_reset
        has_rejected = Simulator.objects.filter(session=session, student=session.client, status='rejected').exists()
        context_reset = request.POST.get('context_reset', 'false') == 'true' or has_rejected

        # Opciones de PDF para regeneración
        regenerate_option = request.POST.get('regenerate_option', 'keep')
        if regenerate_option == 'replace':
            # Eliminar PDFs existentes y usar los nuevos
            SessionMaterial.objects.filter(session=session, material_type=SessionMaterial.MaterialType.PDF_MATERIAL).delete()

        # Si el tutor desmarcó materiales específicos, eliminarlos
        use_materials = request.POST.getlist('use_materials')
        if use_materials:
            pdf_materials.exclude(pk__in=use_materials).delete()

        success, message = dispatch_simulator_generation(
            session, student=session.client, context_reset=context_reset, instructions=instructions)
        if success:
            Simulator.objects.filter(session=session, student=session.client, status='rejected').update(generation_status='failed')
            messages.success(request, message)
            return redirect('tutor_session_history')
        else:
            messages.error(request, message)
            return redirect('tutor_session_history')

    def get(self, request, session_pk):
        return redirect('tutor_session_history')


class ReinforcementGenerateView(ClientRequiredMixin, View):
    """
    Student triggers generation of an adaptive reinforcement
    simulator from results of a completed attempt.
    """

    def post(self, request, pk, attempt_pk):
        simulator = get_object_or_404(Simulator, pk=pk, student=request.user)
        attempt = get_object_or_404(
            SimulatorAttempt, pk=attempt_pk, simulator=simulator, student=request.user)
        # Each retry creates a new attempt row, so a stale page may reference
        # an attempt that is not completed or is no longer the current one.
        if attempt.status != 'completed':
            messages.error(request, 'Este intento ya no está disponible para reforzar — vuelve a completar el simulacro.')
            return redirect('simulators:list')
        success, message = generate_reinforcement_simulator(attempt, request.user)
        if success:
            messages.success(request, message)
            return redirect('simulators:list')
        else:
            messages.error(request, message)
            return redirect('simulators:results', pk=pk, attempt_pk=attempt_pk)

    def get(self, request, pk, attempt_pk):
        return redirect('simulators:results', pk=pk, attempt_pk=attempt_pk)


class SimulatorAnswerSaveView(ClientRequiredMixin, View):
    """
    Guarda una respuesta individual durante un intento en progreso.
    Llamado via fetch POST desde attempt.html al cambiar cada opción.
    Retorna JSON {ok: true} o {ok: false, error: str}.
    """

    def post(self, request, pk, attempt_pk):
        simulator = get_object_or_404(Simulator, pk=pk, student=request.user, status='approved')
        attempt = get_object_or_404(
            SimulatorAttempt, pk=attempt_pk, simulator=simulator, student=request.user, status='in_progress')

        try:
            body = json.loads(request.body)
            question_id = int(body.get('question_id'))
            selected = body.get('selected_option')
        except (ValueError, TypeError, KeyError):
            return JsonResponse({'ok': False, 'error': 'Payload inválido'}, status=400)

        if selected not in ('A', 'B', 'C', 'D', None):
            return JsonResponse({'ok': False, 'error': 'Opción inválida'}, status=400)

        question = get_object_or_404(SimulatorQuestion, pk=question_id, simulator=simulator, is_active=True)

        # Defense-in-depth: re-check attempt status fresh from DB right before write.
        # A stale autosave request that arrives after the submit has already completed
        # must NOT overwrite the submit's final answers.
        if not SimulatorAttempt.objects.filter(pk=attempt.pk, status='in_progress').exists():
            return JsonResponse({'ok': False, 'error': 'Este intento ya fue completado.'}, status=409)

        # selected llega como letra VISIBLE — convertir a letra REAL usando option_map
        real_selected = selected
        if selected:
            q_map = attempt.option_map.get(str(question_id), {})
            real_selected = q_map.get(selected, selected)

        SimulatorResponse.objects.update_or_create(
            attempt=attempt, question_id=question.id,
            defaults={'selected_option': real_selected, 'time_spent_seconds': 0})
        return JsonResponse({'ok': True})

    def get(self, request, pk, attempt_pk):
        return JsonResponse({'ok': False, 'error': 'Method not allowed'}, status=405)


# ═══════════════════════════════════════════════════════════════
# RUTA 2: CREACIÓN MANUAL CON BORRADORES
# ═══════════════════════════════════════════════════════════════

class SimulatorManualCreateView(TutorRequiredMixin, TemplateView):
    """
    Vista para crear un simulador manualmente pregunta por pregunta.
    El simulador permanece en DRAFT hasta que el tutor lo publique.
    """
    template_name = 'simulators/simulator_manual_create.html'

    def dispatch(self, request, *args, **kwargs):
        self.session = get_object_or_404(ClassSession, pk=kwargs['session_pk'], tutor=request.user, status='completed')
        is_complete, missing = check_session_materials_complete(self.session)
        if not is_complete:
            messages.error(request, 'Para crear el simulacro manual primero debes completar: ' + ', '.join(missing) + '.')
            return redirect('tutor_session_history')
        if has_active_simulator(self.session):
            messages.warning(request, 'Ya existe un simulador activo para esta sesión.')
            return redirect('tutor_session_history')
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        # The draft row is created lazily on the first question save, so an
        # abandoned visit to this page never leaves an empty draft behind.
        simulator = self.session.simulators.filter(status='draft', generation_mode='manual').first()
        context['session'] = self.session
        context['simulator'] = simulator
        if simulator:
            context['questions'] = simulator.questions.filter(is_active=True).order_by('order')
            context['question_count'] = simulator.question_count
        else:
            context['questions'] = []
            context['question_count'] = 0

        editing_question = None
        edit_pk = self.request.GET.get('edit')
        if edit_pk:
            if simulator:
                editing_question = simulator.questions.filter(pk=edit_pk, is_active=True).first()
            if not editing_question:
                messages.warning(self.request, 'La pregunta que intentas editar no existe o no pertenece a este simulador.')
        context['editing_question'] = editing_question
        return context


class ManualQuestionSaveView(TutorRequiredMixin, View):
    """
    Guarda una pregunta individual en un simulador manual (DRAFT).
    Retorna JSON con el contador actualizado.
    """
    def post(self, request, pk=None, session_pk=None):
        if pk is not None:
            simulator = get_object_or_404(Simulator, pk=pk, tutor=request.user, status='draft', generation_mode='manual')
        else:
            # First save for the session: the draft is created here (lazily),
            # never on the GET of the manual-create page.
            session = get_object_or_404(ClassSession, pk=session_pk, tutor=request.user, status='completed')
            # The manual-create page applies this same guard, but the save
            # endpoint is reachable on its own and must not bypass it.
            if has_active_simulator(session):
                return JsonResponse(
                    {'ok': False, 'error': 'Ya existe un simulador activo para esta sesión.'}, status=409)
            simulator, _ = Simulator.objects.get_or_create(
                session=session, tutor=session.tutor, student=session.client,
                status='draft', generation_mode='manual',
                defaults={
                    'title': f'Manual — {session.subject_ref.name if session.subject_ref else "Sin materia"}',
                    'subject_ref': session.subject_ref,
                })

        data, errors = _validate_question_data(request)
        if errors:
            return JsonResponse({'ok': False, 'errors': errors}, status=400)

        question_pk = request.POST.get('question_pk', '').strip()
        option_a_image = request.FILES.get('option_a_image')
        option_b_image = request.FILES.get('option_b_image')
        option_c_image = request.FILES.get('option_c_image')
        option_d_image = request.FILES.get('option_d_image')

        if not question_pk and simulator.question_count >= TARGET_QUESTIONS:
            return JsonResponse(
                {'ok': False, 'errors': [f'El simulacro ya tiene {TARGET_QUESTIONS} preguntas. No se pueden agregar más.']},
                status=400)

        if question_pk:
            question = get_object_or_404(SimulatorQuestion, pk=question_pk, simulator=simulator)
            for field in ('statement', 'option_a', 'option_b', 'option_c', 'option_d', 'correct_option', 'explanation', 'difficulty', 'topic_tag'):
                setattr(question, field, data[field])
            if data.get('image'):
                question.image = data['image']
            if option_a_image:
                question.option_a_image = option_a_image
            if option_b_image:
                question.option_b_image = option_b_image
            if option_c_image:
                question.option_c_image = option_c_image
            if option_d_image:
                question.option_d_image = option_d_image
            apply_question_image_deletions(question, request)
            question.save()
        else:
            question = _create_question(simulator, data,
                option_a_image=option_a_image, option_b_image=option_b_image,
                option_c_image=option_c_image, option_d_image=option_d_image)

        simulator.draft_question_count = simulator.question_count
        simulator.save(update_fields=['draft_question_count'])

        return JsonResponse({'ok': True, 'question_count': simulator.question_count})


class ManualQuestionDeleteView(TutorRequiredMixin, View):
    """
    Elimina una pregunta de un simulador en borrador (soft-delete via is_active=False).
    """
    def post(self, request, pk, question_pk):
        simulator = get_object_or_404(Simulator, pk=pk, tutor=request.user, status='draft', generation_mode='manual')
        question = get_object_or_404(SimulatorQuestion, pk=question_pk, simulator=simulator)
        question.is_active = False
        question.save(update_fields=['is_active'])

        simulator.draft_question_count = simulator.question_count
        simulator.save(update_fields=['draft_question_count'])

        return JsonResponse({'ok': True, 'question_count': simulator.question_count})


class SimulatorPublishView(TutorRequiredMixin, View):
    """
    Publica un simulador manual: cambia DRAFT → APPROVED.
    No pasa por auditoría Grok.
    """
    def post(self, request, pk):
        simulator = get_object_or_404(Simulator, pk=pk, tutor=request.user, status='draft', generation_mode='manual')
        if simulator.question_count != TARGET_QUESTIONS:
            if simulator.question_count < TARGET_QUESTIONS:
                faltantes = TARGET_QUESTIONS - simulator.question_count
                messages.error(request, f'El simulacro debe tener exactamente {TARGET_QUESTIONS} preguntas. '
                               f'Actualmente tiene {simulator.question_count}, faltan {faltantes}.')
            else:
                sobrantes = simulator.question_count - TARGET_QUESTIONS
                messages.error(request, f'El simulacro debe tener exactamente {TARGET_QUESTIONS} preguntas. '
                               f'Actualmente tiene {simulator.question_count}, sobran {sobrantes}.')
            return redirect('simulators:manual_create', session_pk=simulator.session.pk)
        simulator.status = 'approved'
        simulator.published_at = timezone.now()
        simulator.save(update_fields=['status', 'published_at'])

        notify_student_and_release_commission(simulator, 'publicado', 'SimulatorPublishView')
        messages.success(request, f'Simulacro publicado con {simulator.question_count} preguntas.')
        return redirect('tutor_session_history')


class ManualSimulatorDiscardView(TutorRequiredMixin, View):
    """
    Descarta un borrador manual y lo elimina completamente.
    Permite al tutor empezar de nuevo si el borrador actual no le sirve.
    """
    def post(self, request, pk):
        simulator = get_object_or_404(Simulator, pk=pk, tutor=request.user, status='draft', generation_mode='manual')
        simulator.delete()
        messages.info(request, 'Borrador descartado.')
        return redirect('tutor_session_history')


class ApprovedSimulatorDeleteView(TutorRequiredMixin, View):
    """
    Elimina COMPLETAMENTE un simulador aprobado (IA o manual),
    incluyendo todas sus preguntas e intentos de estudiante,
    para permitir que el tutor cambie de estrategia (IA ↔ manual).
    Borrado real, no soft-delete.
    """
    def post(self, request, pk):
        simulator = get_object_or_404(Simulator, pk=pk, tutor=request.user, status='approved')
        title = simulator.title
        simulator.delete()
        messages.warning(request, f'Simulacro "{title}" eliminado completamente. '
                         f'Ya puedes crear uno nuevo (IA o manual) para esta sesión.')
        return redirect('tutor_session_history')


# ═══════════════════════════════════════════════════════════════
# RUTA 3: EDICIÓN POST-GENERACIÓN IA
# ═══════════════════════════════════════════════════════════════

class SimulatorEditView(TutorRequiredMixin, TemplateView):
    """
    Vista para editar un simulador post-generación IA.
    Accesible cuando status IN ['audited', 'editing', 'pending_approval'].
    """
    template_name = 'simulators/simulator_edit.html'

    def dispatch(self, request, *args, **kwargs):
        self.simulator = get_object_or_404(
            Simulator, pk=kwargs['pk'], tutor=request.user,
            # 'approved' excluded: post-approval edits are disallowed; quality issues go through the student-report system
            status__in=['audited', 'editing', 'pending_approval'])
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        questions = self.simulator.questions.filter(is_active=True).order_by('order')
        context['simulator'] = self.simulator
        context['questions'] = questions
        context['audit_result'] = self.simulator.audit_result or {}
        context['question_count'] = questions.count()
        return context


class QuestionInlineEditView(TutorRequiredMixin, View):
    """
    Edición de una pregunta individual vía POST multipart/form-data.
    Acepta texto + hasta 5 imágenes (enunciado + 4 opciones) en
    una sola petición. Cambia status a EDITING si estaba en
    AUDITED/PENDING_APPROVAL.
    """
    def post(self, request, pk, question_pk):
        simulator = get_object_or_404(
            Simulator, pk=pk, tutor=request.user,
            # 'approved' excluded: post-approval edits are disallowed; quality issues go through the student-report system
            status__in=['audited', 'editing', 'pending_approval'])
        question = get_object_or_404(SimulatorQuestion, pk=question_pk, simulator=simulator, is_active=True)

        EDITABLE_FIELDS = {'statement', 'option_a', 'option_b', 'option_c', 'option_d',
                           'correct_option', 'explanation', 'topic_tag', 'difficulty'}
        VALID_OPTIONS = {'A', 'B', 'C', 'D'}
        VALID_DIFFICULTIES = {'low', 'medium', 'high'}

        updated = []
        for field in EDITABLE_FIELDS:
            if field not in request.POST:
                continue
            value = request.POST.get(field, '').strip()
            if field == 'correct_option' and value not in VALID_OPTIONS:
                return JsonResponse({'ok': False, 'error': 'correct_option debe ser A, B, C o D'}, status=400)
            if field == 'difficulty' and value not in VALID_DIFFICULTIES:
                return JsonResponse({'ok': False, 'error': 'difficulty debe ser low, medium o high'}, status=400)
            if not value:
                return JsonResponse({'ok': False, 'error': f'Campo {field} no puede estar vacío'}, status=400)
            setattr(question, field, value)
            updated.append(field)

        # Imágenes: solo sobreescribir si se envió un archivo nuevo
        for field_name in QUESTION_IMAGE_FIELDS:
            file_obj = request.FILES.get(field_name)
            if file_obj:
                setattr(question, field_name, file_obj)
                updated.append(field_name)

        updated.extend(apply_question_image_deletions(question, request))

        if not updated:
            return JsonResponse({'ok': False, 'error': 'Sin campos válidos para actualizar'}, status=400)

        question.save(update_fields=list(set(updated)))

        if simulator.status in ('audited', 'pending_approval'):
            simulator.status = 'editing'
            simulator.save(update_fields=['status'])

        return JsonResponse({'ok': True, 'updated_fields': updated})


class QuestionInlineDeleteView(TutorRequiredMixin, View):
    """
    Soft-delete de una pregunta individual en simulador post-IA.
    """
    def post(self, request, pk, question_pk):
        simulator = get_object_or_404(
            Simulator, pk=pk, tutor=request.user,
            # 'approved' excluded: post-approval edits are disallowed; quality issues go through the student-report system
            status__in=['audited', 'editing', 'pending_approval'])
        question = get_object_or_404(SimulatorQuestion, pk=question_pk, simulator=simulator, is_active=True)
        question.is_active = False
        question.save(update_fields=['is_active'])

        if simulator.status in ('audited', 'pending_approval'):
            simulator.status = 'editing'
            simulator.save(update_fields=['status'])

        return JsonResponse({'ok': True, 'remaining': simulator.question_count})


class QuestionInlineAddView(TutorRequiredMixin, View):
    """
    Agrega una pregunta manual a un simulador post-IA (mismo form que ruta manual).
    """
    def post(self, request, pk):
        simulator = get_object_or_404(
            Simulator, pk=pk, tutor=request.user,
            # 'approved' excluded: post-approval edits are disallowed; quality issues go through the student-report system
            status__in=['audited', 'editing', 'pending_approval'])

        if simulator.question_count >= TARGET_QUESTIONS:
            return JsonResponse(
                {'ok': False, 'errors': [f'El simulacro ya tiene {TARGET_QUESTIONS} preguntas. No se pueden agregar más.']},
                status=400)

        data, errors = _validate_question_data(request)
        if errors:
            return JsonResponse({'ok': False, 'errors': errors}, status=400)

        question = _create_question(simulator, data)

        if simulator.status in ('audited', 'pending_approval'):
            simulator.status = 'editing'
            simulator.save(update_fields=['status'])

        return JsonResponse({'ok': True, 'question_pk': question.pk, 'question_count': simulator.question_count})


class SimulatorApproveView(TutorRequiredMixin, View):
    """
    Aprueba un simulacro post-IA o post-edición.
    Cambia status a APPROVED.
    """
    def get_simulator(self, request, pk):
        return get_object_or_404(
            Simulator, pk=pk, tutor=request.user, status__in=['audited', 'editing', 'pending_approval'])

    def post(self, request, pk):
        simulator = self.get_simulator(request, pk)
        feedback = request.POST.get('feedback', '').strip()
        now = timezone.now()

        simulator.status = 'approved'
        simulator.tutor_reviewed_at = now
        simulator.tutor_feedback = feedback or None
        simulator.save(update_fields=['status', 'tutor_reviewed_at', 'tutor_feedback'])

        notify_student_and_release_commission(simulator, 'aprobado', 'SimulatorApproveView')
        messages.success(request, 'Simulacro aprobado.')
        return redirect('tutor_session_history')


class SimulatorRejectView(TutorRequiredMixin, View):
    """
    Rechaza un simulacro. Cambia status a REJECTED.
    El tutor puede luego regenerar con IA o crear manual.
    """
    def post(self, request, pk):
        simulator = get_object_or_404(
            Simulator, pk=pk, tutor=request.user, status__in=['audited', 'editing', 'pending_approval'])
        feedback = request.POST.get('feedback', '').strip()
        now = timezone.now()

        simulator.status = 'rejected'
        simulator.tutor_reviewed_at = now
        simulator.tutor_feedback = feedback
        simulator.save(update_fields=['status', 'tutor_reviewed_at', 'tutor_feedback'])

        messages.warning(request, 'Simulacro rechazado. Puedes generar uno nuevo o crear manualmente.')
        return redirect('tutor_session_history')


@method_decorator(csrf_exempt, name='dispatch')
class SimulatorGenerationCallbackView(View):
    """
    Webhook receiver for ai_proxy microservice callbacks.
    Handles both Stage 1 (gen-{pk}) and Stage 2 (audit-{pk}) completions.
    Authenticated via X-Internal-Secret header, not user session.
    """

    def post(self, request):
        secret = settings.INTERNAL_API_SECRET
        header_val = request.headers.get('X-Internal-Secret', '')
        if not secret or header_val != secret:
            return HttpResponse(status=401)

        try:
            body = json.loads(request.body)
        except json.JSONDecodeError:
            return HttpResponse(status=400)

        job_id = body.get('job_id', '')
        status = body.get('status', '')
        if not job_id or status not in ('done', 'failed'):
            return HttpResponse(status=400)

        if job_id.startswith('gen-'):
            return self._handle_gen_callback(body)
        elif job_id.startswith('audit-'):
            return self._handle_audit_callback(body)
        else:
            return HttpResponse(status=400)

    def _parse_callback_job_id(self, body, prefix):
        pk_str = body['job_id'].replace(f'{prefix}-', '', 1)
        try:
            pk = int(pk_str)
        except (ValueError, TypeError):
            return None, None, HttpResponse(status=400)
        return pk_str, pk, None

    def _handle_gen_callback(self, body):
        pk_str, pk, err = self._parse_callback_job_id(body, 'gen')
        if err:
            return err

        with transaction.atomic():
            try:
                simulator = Simulator.objects.select_for_update().get(pk=pk)
            except Simulator.DoesNotExist:
                logger.warning("gen callback: simulator %s not found", pk_str)
                return HttpResponse(status=200)

            if body['status'] == 'failed':
                simulator.generation_status = 'failed'
                simulator.generation_error = body.get('error', 'Unknown error')
                simulator.save(update_fields=['generation_status', 'generation_error'])
                return HttpResponse(status=200)

            raw_data = body.get('result')
            questions = validate_questions(raw_data) if raw_data else None
            if questions is None:
                simulator.generation_status = 'failed'
                simulator.generation_error = 'La IA no generó preguntas válidas.'
                simulator.save(update_fields=['generation_status', 'generation_error'])
                return HttpResponse(status=200)

            if len(questions) > TARGET_QUESTIONS:
                logger.warning("gen callback: simulator %s — truncating %d to %d", pk, len(questions), TARGET_QUESTIONS)
                questions = questions[:TARGET_QUESTIONS]

            simulator.pending_audit_questions = questions
            simulator.save(update_fields=['pending_audit_questions'])

        # Dispatch Stage 2 (audit) outside atomic block
        audit_system, audit_user = build_audit_prompts(questions, simulator.subject_ref)
        if not settings.DJANGO_PUBLIC_URL:
            logger.warning("gen callback: DJANGO_PUBLIC_URL not configured — falling back to sync audit")
            questions, audit_report = parse_audit_response(None, questions)
            self._finalize_simulator(simulator, questions, audit_report)
            return HttpResponse(status=200)

        callback_url = f"{settings.DJANGO_PUBLIC_URL.rstrip('/')}/simulators/internal/generation-callback/"

        audit_payload = {
            "job_id": f"audit-{pk}",
            "provider": "grok",
            "system_prompt": audit_system,
            "user_prompt": audit_user,
            "callback_url": callback_url,
        }

        ok, info = post_generation_job(audit_payload)
        if ok:
            logger.info("gen callback: dispatched audit-%s to ai_proxy", pk)
        else:
            logger.warning("gen callback: failed to dispatch audit-%s, falling back to sync: %s", pk, info)
            questions, audit_report = parse_audit_response(None, questions)
            self._finalize_simulator(simulator, questions, audit_report)

        return HttpResponse(status=200)

    def _handle_audit_callback(self, body):
        pk_str, pk, err = self._parse_callback_job_id(body, 'audit')
        if err:
            return err

        with transaction.atomic():
            try:
                simulator = Simulator.objects.select_for_update().get(pk=pk)
            except Simulator.DoesNotExist:
                logger.warning("audit callback: simulator %s not found", pk_str)
                return HttpResponse(status=200)

            fallback = simulator.pending_audit_questions or []
            if body['status'] == 'done':
                questions, audit_report = parse_audit_response(body.get('result'), fallback)
            else:
                questions, audit_report = parse_audit_response(None, fallback)

            self._finalize_simulator(simulator, questions, audit_report)

        return HttpResponse(status=200)

    def _finalize_simulator(self, simulator, questions, audit_report):
        if not questions:
            logger.error("_finalize_simulator: no questions for simulator %s — marking failed", simulator.pk)
            simulator.generation_status = 'failed'
            simulator.generation_error = 'No se recibieron preguntas válidas.'
            simulator.audit_result = audit_report
            simulator.pending_audit_questions = None
            simulator.save(update_fields=['generation_status', 'generation_error', 'audit_result', 'pending_audit_questions'])
            return

        simulator.audit_result = audit_report

        for old_q in SimulatorQuestion.objects.filter(simulator=simulator):
            old_q.delete()
        for i, q in enumerate(questions, start=1):
            SimulatorQuestion.objects.create(
                simulator=simulator, order=i, topic_tag=q['topic_tag'], difficulty=q['difficulty'],
                statement=q['statement'], option_a=q['option_a'], option_b=q['option_b'],
                option_c=q['option_c'], option_d=q['option_d'], correct_option=q['correct_option'],
                explanation=q.get('explanation', ''), is_active=True)

        simulator.generation_status = 'done'
        simulator.status = 'audited'
        simulator.pending_audit_questions = None
        simulator.published_at = timezone.now()
        simulator.save(update_fields=['generation_status', 'status', 'audit_result', 'pending_audit_questions', 'published_at'])

        logger.info("Simulator %s: finalized with %d questions, audit %s",
                    simulator.pk, len(questions), "passed" if audit_report.get("passed") else "fallback")


class SimulatorGenerationStatusView(TutorRequiredMixin, View):
    """Read-only probe used by the session page's fallback poll."""

    def get(self, request, pk):
        simulator = get_object_or_404(Simulator, pk=pk, tutor=request.user)
        return JsonResponse({'generation_status': simulator.generation_status})