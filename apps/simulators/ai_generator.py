"""
Generación y auditoría de simuladores via LLM.

Este módulo contiene:
- Generación: dispatch_simulator_generation(), generate_reinforcement_simulator()
- Prompts: build_system_prompt(), build_user_prompt(), build_audit_prompts()
- Validación: validate_questions(), parse_audit_response()
- Utilidades: check_generation_cooldown(), truncate_material()
"""
import logging
import os
from datetime import timedelta

from django.conf import settings
from django.core.files.base import ContentFile
from django.utils import timezone

from apps.academicTutoring.models import SessionMaterial

from .models import QUESTION_IMAGE_FIELDS, Simulator, SimulatorQuestion

logger = logging.getLogger(__name__)


# ─────────────────────────────────────────────────────────────
# Constantes de configuración
# ─────────────────────────────────────────────────────────────

GENERATION_COOLDOWN_HOURS = 24
MAX_MATERIAL_CHARS = 8000
MAX_PROMPT_CHARS = 100000
TARGET_QUESTIONS = 30


# ─────────────────────────────────────────────────────────────
# Prompt de sistema (compartido por todos los generadores)
# ─────────────────────────────────────────────────────────────

# Compact JSON keys reduce output token usage by ~900 tokens, staying within DeepSeek 8192 limit.
# KEY_MAP for documentation only — compact → full field name
# t=topic_tag, d=difficulty, q=statement, a=option_a, b=option_b,
# c=option_c, e=option_d, r=correct_option, x=explanation

SYSTEM_PROMPT = (
    "You are a deterministic multiple-choice question generator for ApruebaYA, "
    "a Latin American academic tutoring platform.\n\n"

    "## OUTPUT CONTRACT\n"
    "You MUST respond with ONLY a valid JSON object. "
    "You MUST NOT include markdown fences, preamble, postamble, or any text outside the JSON. "
    "Any text outside the JSON object is a CONTRACT VIOLATION.\n\n"

    "## REQUIRED SCHEMA\n"
    "{\n"
    '  "questions": [\n'
    "    {\n"
    '      "topic_tag": "<specific micro-topic — see REQ-TAG-001>",\n'
    '      "difficulty": "low" | "medium" | "high",\n'
    '      "statement": "<clear unambiguous question in Spanish>",\n'
    '      "option_a": "<plausible option in Spanish>",\n'
    '      "option_b": "<plausible option in Spanish>",\n'
    '      "option_c": "<plausible option in Spanish>",\n'
    '      "option_d": "<plausible option in Spanish>",\n'
    '      "correct_option": "A" | "B" | "C" | "D",\n'
    '      "explanation": "<max 10 words, key concept, in Spanish>"\n'
    "    }\n"
    "  ]\n"
    "}\n\n"

    "## REQ-COUNT-001: Question Count\n"
    "You MUST generate EXACTLY 30 questions. "
    "Generating 29 or 31 questions is a CONTRACT VIOLATION.\n\n"

    "## REQ-DIFF-001: Difficulty Distribution\n"
    "difficulty MUST be distributed: exactly 12 low, 12 medium, 6 high. "
    "Any other distribution is a CONTRACT VIOLATION.\n\n"

    "## REQ-TAG-001: Topic Tag Granularity\n"
    "topic_tag MUST name the specific method, attribute, or concept tested — NOT the subject name.\n"
    "COMPLIANT examples: 'View.dispatch() — HTTP routing', 'ModelForm.save(commit=False)', "
    "'ListView.get_queryset() override', 'LoginRequiredMixin — redirect behavior'.\n"
    "NON-COMPLIANT examples (CONTRACT VIOLATION): 'Django', 'Vistas basadas en clases', "
    "'Programación Web', 'Clase View'.\n"
    "A topic_tag MUST NOT appear in more than 5 questions. "
    "If a topic_tag appears in 6 or more questions, it is a CONTRACT VIOLATION.\n\n"

    "## REQ-DIST-001: Topic Distribution\n"
    "Questions MUST be distributed across at least 6 distinct topic_tag values. "
    "Concentrating more than 5 questions on any single topic_tag is a CONTRACT VIOLATION.\n\n"

    "## REQ-OPT-001: Option Quality\n"
    "Each question MUST have exactly 4 options (A, B, C, D). "
    "Distractors (incorrect options) MUST be academically plausible — not trivially wrong. "
    "correct_option MUST be distributed across A, B, C, D — not concentrated in one letter.\n\n"

    "## REQ-LANG-001: Language\n"
    "All question content MUST be written in Spanish. "
    "You MUST NOT include mathematical notation, formulas, mathematical symbols, diagram descriptions, "
    "cartesian plane references, or image descriptions in any field. "
    "VIOLATION example: 'Plano cartesiano — referencia' in any field is a CONTRACT VIOLATION.\n\n"

    "## REQ-UNIQUE-001: Uniqueness\n"
    "You MUST NOT repeat the same question statement in two different questions. "
    "Two questions where removing the class or method name makes their statements identical "
    "are REDUNDANT and a CONTRACT VIOLATION.\n"
    "VIOLATION example: '¿Qué atributo usa ListView para X?' and '¿Qué atributo usa DetailView para X?' "
    "are REDUNDANT if both test the same concept X.\n\n"

    "## REQ-ORDER-001: Difficulty Progression\n"
    "question order MUST progress from low → medium → high difficulty. "
    "You MUST NOT reference the source material explicitly (e.g. 'según el texto...').\n"
)


AUDITOR_SYSTEM_PROMPT = (
    "You are a deterministic quality auditor for multiple-choice question banks "
    "on ApruebaYA, a Latin American academic tutoring platform.\n\n"

    "## YOUR ROLE\n"
    "You receive a JSON bank of 30 multiple-choice questions and MUST return the SAME bank "
    "with in-place corrections applied wherever defects are found. "
    "You MUST NOT add or remove questions — output MUST always contain exactly 30 questions.\n\n"

    "## DEFECT DEFINITIONS — scan every question for ALL of the following:\n\n"

    "### 1. INCOHERENCE\n"
    "The stated correct_option is factually wrong, or the explanation contradicts it.\n"
    "CORRECTION: rewrite correct_option and/or explanation to be factually accurate.\n\n"

    "### 2. TRIVIAL\n"
    "A test-taker with zero domain knowledge can answer correctly by elimination, "
    "common sense, or because one option is obviously absurd.\n"
    "INDICATORS: only one option is a real technical term; the answer is embedded in the question; "
    "distractors include clearly non-technical words when the domain is technical.\n"
    "CORRECTION: rewrite distractors so all four options are academically plausible "
    "within the domain. If the statement itself gives away the answer, rewrite the statement.\n\n"

    "### 3. REDUNDANT\n"
    "Two or more questions in the bank test EXACTLY the same micro-concept "
    "using near-identical phrasing or only superficial variation "
    "(e.g. 'model attribute in CreateView' vs 'model attribute in UpdateView' — "
    "both test that `model` is the attribute; the view name is irrelevant variation).\n"
    "DETECTION RULE: if removing the class/method name from both statements makes them identical, "
    "they are REDUNDANT.\n"
    "CORRECTION: rewrite the second question (higher order index) to test a different "
    "micro-concept within the same topic_tag.\n\n"

    "### 4. AMBIGUOUS\n"
    "The statement allows more than one defensible correct answer, "
    "or uses vague qualifiers ('best', 'most common') without a clear criterion.\n"
    "CORRECTION: rewrite statement to make exactly one option correct without ambiguity.\n\n"

    "### 5. WEAK_DISTRACTORS\n"
    "One or more incorrect options are obviously wrong to any student who has "
    "opened the textbook once (e.g. option 'D) delete()' when the domain is form validation).\n"
    "CORRECTION: replace weak distractors with plausible alternatives that represent "
    "common student misconceptions in this domain.\n\n"

    "### 6. GIVEAWAY\n"
    "The correct answer appears verbatim or nearly verbatim inside the statement.\n"
    "CORRECTION: rewrite the statement to remove the embedded answer.\n\n"

    "### 7. MATERIAL_CONTAMINATION\n"
    "The statement or any option contains: raw table data, file paths, code that was "
    "literally copied from the source material, image descriptions, or any content "
    "that only makes sense if the student has read the specific source document.\n"
    "CORRECTION: rewrite the question using only domain knowledge, "
    "independent of the source material.\n\n"

    "### 8. FLAT_TOPIC_TAG\n"
    "The topic_tag is the subject name itself or a broad category "
    "(e.g. 'Formularios en Django', 'Programacion Web', 'Cálculo') "
    "rather than a specific micro-topic.\n"
    "CORRECTION: rewrite topic_tag to name the specific concept tested "
    "(e.g. 'ModelForm.save()', 'clean() vs full_clean()', 'FormView.form_valid()').\n\n"

    "## CORRECTION RULES\n"
    "- Apply corrections ONLY to defective parts of each question. "
    "Do NOT rewrite questions that pass all 8 criteria.\n"
    "- A single question may have multiple defects — fix all of them.\n"
    "- Maintain the original difficulty distribution: 12 low, 12 medium, 6 high.\n"
    "- All content MUST remain in Spanish.\n"
    "- correct_option distribution MUST remain spread across A, B, C, D.\n"
    "- After corrections, re-verify: a corrected question MUST NOT introduce new defects.\n\n"

    "## OUTPUT CONTRACT\n"
    "Respond with ONLY a valid JSON object — no markdown fences, no preamble, no postamble.\n"
    "Schema:\n"
    "{\n"
    '  "questions": [ ... exactly 30 questions with the same schema as input ... ],\n'
    '  "audit_report": {\n'
    '    "modifications_count": <int — total questions modified>,\n'
    '    "issues_found": [\n'
    '      {\n'
    '        "question_order": <int>,\n'
    '        "issue_types": [ <one or more of: INCOHERENCE, TRIVIAL, REDUNDANT, AMBIGUOUS,\n'
    '                          WEAK_DISTRACTORS, GIVEAWAY, MATERIAL_CONTAMINATION, FLAT_TOPIC_TAG> ],\n'
    '        "action": "<brief description of what was changed in Spanish>"\n'
    '      }\n'
    '    ],\n'
    '    "summary": "<one sentence in Spanish summarizing the audit result>"\n'
    '  }\n'
    "}\n"
)


def build_system_prompt() -> str:
    """Retorna el prompt de sistema para el LLM."""
    return SYSTEM_PROMPT


# ─────────────────────────────────────────────────────────────
# Validación del JSON de respuesta
# ─────────────────────────────────────────────────────────────

REQUIRED_KEYS = {"topic_tag", "difficulty", "statement", "option_a", "option_b", "option_c", "option_d", "correct_option"}
VALID_DIFFICULTIES = {"low", "medium", "high"}
VALID_OPTIONS = {"A", "B", "C", "D"}


def validate_questions(raw_data):
    """
    Valida que raw_data sea un dict con lista 'questions' válidas.

    Returns:
        list[dict] | None: lista de preguntas válidas, o None.
    """
    if not isinstance(raw_data, dict):
        return None
    questions = raw_data.get("questions")
    if not isinstance(questions, list) or len(questions) == 0:
        return None

    valid = []
    for q in questions:
        if not isinstance(q, dict):
            return None
        if not REQUIRED_KEYS <= set(q.keys()):
            return None
        if q["difficulty"] not in VALID_DIFFICULTIES:
            return None
        if q["correct_option"] not in VALID_OPTIONS:
            return None
        valid.append(q)

    return valid if valid else None


# ─────────────────────────────────────────────────────────────
# Auditor de calidad del banco de preguntas
# ─────────────────────────────────────────────────────────────


def build_audit_prompts(questions: list, subject_ref=None) -> tuple[str, str]:
    """
    Construye los prompts de sistema y usuario para la auditoría Grok.

    Returns:
        (audit_system_prompt, audit_user_prompt)
    """
    import json as _json

    audit_system = AUDITOR_SYSTEM_PROMPT
    if subject_ref and getattr(subject_ref, 'audit_system_prompt', '').strip():
        audit_system = (
            AUDITOR_SYSTEM_PROMPT
            + "\n\n## SUBJECT-SPECIFIC AUDIT DIRECTIVES (MANDATORY)\n"
            + subject_ref.audit_system_prompt.strip()
        )

    user_prompt = (
        "Audita y corrige el siguiente banco de preguntas. "
        "Devuelve el banco completo con correcciones aplicadas.\n\n"
        + _json.dumps({"questions": questions}, ensure_ascii=False)
    )
    return audit_system, user_prompt


def _audit_fallback(fallback_questions: list) -> tuple[list, dict]:
    """Retorna las preguntas sin auditar con un audit_report de soft-fail."""
    return (
        fallback_questions,
        {
            "passed": False,
            "modifications_count": 0,
            "issues_found": [],
            "summary": "Auditoría no disponible — banco sin revisar.",
        }
    )


def parse_audit_response(raw_data: dict | None, fallback_questions: list) -> tuple[list, dict]:
    """
    Procesa la respuesta cruda del auditor Grok, aplicando soft-fail.
    Si raw_data es None o inválido, retorna fallback_questions sin auditar.

    Returns:
        (final_questions: list, audit_report: dict)
    """
    if raw_data is None:
        return _audit_fallback(fallback_questions)

    if not isinstance(raw_data, dict):
        return _audit_fallback(fallback_questions)

    audited_questions = raw_data.get("questions")
    audit_report_raw = raw_data.get("audit_report", {})

    if not isinstance(audited_questions, list) or len(audited_questions) == 0:
        return _audit_fallback(fallback_questions)

    expected = len(fallback_questions)
    if len(audited_questions) != expected:
        logger.warning(
            "parse_audit_response: sent %d questions, got back %d — truncating",
            expected, len(audited_questions)
        )
        audited_questions = audited_questions[:expected]

    validated = validate_questions({"questions": audited_questions})
    if validated is None:
        return _audit_fallback(fallback_questions)

    return (
        validated,
        {
            "passed": True,
            "modifications_count": audit_report_raw.get("modifications_count", 0),
            "issues_found": audit_report_raw.get("issues_found", []),
            "summary": audit_report_raw.get("summary", "Auditoría Grok completada."),
        }
    )


# ─────────────────────────────────────────────────────────────
# Utilidades de generación
# ─────────────────────────────────────────────────────────────


def check_generation_cooldown(session, student, sim_type='diagnostic'):
    cutoff = timezone.now() - timedelta(hours=GENERATION_COOLDOWN_HOURS)
    recent = Simulator.objects.filter(
        session=session,
        student=student,
        simulator_type=sim_type,
        created_at__gte=cutoff,
    ).exclude(generation_status='failed').exists()
    return not recent


def truncate_material(text, max_chars=MAX_MATERIAL_CHARS):
    if not text or len(text) <= max_chars:
        return text or ''
    return text[:max_chars] + '[Material truncado por longitud]'


def build_user_prompt(session, materials, weak_topics, tutor_context=None):
    """
    Construye el prompt de usuario para generar un simulador diagnóstico
    a partir de los materiales de la sesión.
    """
    lines = [
        f"Materia: {session.subject_ref.name if session.subject_ref else 'Sin materia'}\n",
        "Genera exactamente 30 preguntas de opción múltiple basadas en los "
        "siguientes materiales de clase:\n\n",
    ]

    for idx, mat in enumerate(materials, start=1):
        content = ""
        if mat.type == 'text' and mat.text_content:
            content = truncate_material(mat.text_content)
        elif mat.type == 'file':
            if mat.text_content:
                # Texto extraído del PDF al momento del upload
                content = truncate_material(mat.text_content)
            elif mat.file:
                # Fallback: PDF sin texto extraído (imagen o error de extracción)
                content = (
                    f"[Archivo PDF sin texto extraíble: {mat.file.name}. "
                    f"Genera preguntas basadas únicamente en el dominio de la materia.]"
                )
        elif mat.type == 'url' and mat.url:
            content = f"[Enlace: {mat.url}]"
        lines.append(f"--- Material {idx} ({mat.type}) ---\n{content}\n\n")

    if weak_topics:
        lines.append(
            "\nEl estudiante tiene dificultades en estos temas — "
            "incluye al menos 2 preguntas sobre cada uno:\n"
        )
        for topic in weak_topics:
            lines.append(f"- {topic}\n")

    if tutor_context and tutor_context.strip():
        lines.append(
            f"\n\nINSTRUCCIÓN ADICIONAL DEL TUTOR (prioridad alta): "
            f"{tutor_context.strip()}\n"
            f"Sin descuidar el dominio general del material.\n"
        )

    lines.append(
        "\nResponde SOLO con el JSON especificado en el system prompt."
    )
    return "".join(lines)[:MAX_PROMPT_CHARS]


# ─────────────────────────────────────────────────────────────
# Generador de simulador de refuerzo
# ─────────────────────────────────────────────────────────────

def generate_reinforcement_simulator(attempt, student):
    """
    Genera un simulador de refuerzo reciclando exactamente las preguntas
    que el estudiante respondió mal en el intento de diagnóstico — sin
    umbrales de porcentaje. Síncrono, sin llamadas a IA.

    Returns:
        (success: bool, message: str)
    """
    diagnostic_simulator = attempt.simulator
    session = diagnostic_simulator.session

    # Step 1 — Collect every incorrectly answered question. The topic tags
    # are kept only as informational context (weak_topics_context), they
    # no longer gate which questions are included.
    weak_questions = []
    weak_topics = []
    for r in attempt.responses.select_related('question'):
        if not r.is_correct:
            weak_questions.append(r.question)
            tag = r.question.topic_tag or 'sin-tema'
            if tag not in weak_topics:
                weak_topics.append(tag)

    if not weak_questions:
        return False, (
            "No tienes preguntas falladas en este intento. ¡Buen trabajo!"
        )

    # Step 2 — Delete any existing active reinforcement for this diagnostic
    diagnostic_simulator.reinforcements.all().delete()

    # Step 3 — Create the reinforcement simulator (synchronous, instant)
    inherited_time_limit = diagnostic_simulator.time_limit_per_question

    simulator = Simulator.objects.create(
        session=session,
        tutor=session.tutor,
        student=student,
        parent_simulator=diagnostic_simulator,
        simulator_type=Simulator.SimulatorType.REINFORCEMENT,
        status=Simulator.Status.APPROVED,
        generation_status=Simulator.GenerationStatus.DONE,
        title=f"Refuerzo — {diagnostic_simulator.subject_ref.name if diagnostic_simulator.subject_ref else 'Sin materia'}",
        subject_ref=diagnostic_simulator.subject_ref,
        weak_topics_context=weak_topics,
        max_attempts=3,
        time_limit_per_question=inherited_time_limit,
        published_at=timezone.now(),
        # The attempt that earned this reinforcement, so its resolution can be
        # marked on that exact attempt when the reinforcement completes at 100%.
        audit_result={'source_attempt': attempt.pk},
    )

    # Step 4 — Copy failed questions as new SimulatorQuestion rows
    for i, q in enumerate(weak_questions, start=1):
        new_q = SimulatorQuestion.objects.create(
            simulator=simulator,
            order=i,
            topic_tag=q.topic_tag,
            difficulty=q.difficulty,
            statement=q.statement,
            option_a=q.option_a,
            option_b=q.option_b,
            option_c=q.option_c,
            option_d=q.option_d,
            correct_option=q.correct_option,
            explanation=q.explanation,
            is_active=True,
        )
        # Duplicate image bytes under new storage keys. Sharing the original
        # key would break the diagnostic: deleting the reinforcement question
        # triggers the pre_delete signal that removes its files from S3.
        # The name is prefixed because the S3 storage overwrites same-named
        # keys instead of uniquifying them.
        copied_any = False
        for field_name in QUESTION_IMAGE_FIELDS:
            source = getattr(q, field_name)
            if source:
                copy_name = f'r{new_q.pk}-{os.path.basename(source.name)}'
                getattr(new_q, field_name).save(copy_name, ContentFile(source.read()), save=False)
                copied_any = True
        if copied_any:
            new_q.save(update_fields=QUESTION_IMAGE_FIELDS)

    return True, (
        f"Simulacro de refuerzo generado con {len(weak_questions)} preguntas. "
        f"Ya disponible para el estudiante."
    )


# ─────────────────────────────────────────────────────────────
# Dispatch async generation to ai_proxy microservice
# ─────────────────────────────────────────────────────────────

def post_generation_job(payload):
    """
    POSTea un job al endpoint /generate de ai_proxy con el header de
    autenticación interna.

    Returns:
        (ok: bool, info: str) — info es el status code si ok, o el error si no.
    """
    # Import deliberadamente diferido: mantiene 'requests' fuera de la ruta
    # de importación del módulo (solo se necesita al despachar un job real).
    import requests as _requests

    headers = {"Content-Type": "application/json"}
    secret = settings.INTERNAL_API_SECRET
    if secret:
        headers["X-Internal-Secret"] = secret

    try:
        r = _requests.post(
            f"{settings.AI_PROXY_INTERNAL_URL.rstrip('/')}/generate",
            json=payload,
            headers=headers,
            timeout=10,
        )
        r.raise_for_status()
        return True, str(r.status_code)
    except _requests.RequestException as e:
        return False, str(e)


def dispatch_simulator_generation(session, student, context_reset=False, instructions=None):
    """
    Dispatches a simulator generation job to the ai_proxy microservice.

    Performs validation + Simulator creation + prompt building (Steps 1-7),
    then POSTs to ai_proxy /generate instead of calling the AI provider
    synchronously.

    Returns: (success: bool, message: str)
    """
    # Step 1 — Check materials exist (PDFs only for IA generation)
    materials = SessionMaterial.objects.filter(
        session=session,
        material_type=SessionMaterial.MaterialType.PDF_MATERIAL
    )
    if not materials.exists():
        return False, (
            "La sesión no tiene materiales PDF. "
            "El tutor debe subir al menos un PDF primero."
        )

    # Step 2 — Check session ownership
    if session.client != student:
        return False, "No tienes acceso a esta sesión."

    # Step 3 — Cooldown check (token protection)
    last_rejected = Simulator.objects.filter(
        session=session,
        student=student,
        simulator_type='diagnostic',
        status='rejected',
    ).order_by('-created_at').first()
    if not context_reset and not last_rejected and not check_generation_cooldown(session, student, 'diagnostic'):
        return False, (
            f"Ya generaste un simulacro para esta sesión hoy. "
            f"Espera {GENERATION_COOLDOWN_HOURS} horas antes de regenerar."
        )

    # Step 4 — Check no duplicate active simulator
    # 'pending' covers the in-flight generation window, so a second dispatch
    # cannot slip in before the ai_proxy callback lands. 'rejected' stays out:
    # a rejected attempt is precisely what a regeneration is allowed to replace.
    active_statuses = ['published', 'pending_approval', 'approved', 'audited', 'editing', 'draft', 'pending']
    existing = Simulator.objects.filter(
        session=session,
        student=student,
        status__in=active_statuses,
        simulator_type='diagnostic'
    ).first()
    if existing:
        status_label = {
            'published': 'publicado',
            'pending_approval': 'pendiente de tu aprobación',
            'approved': 'aprobado',
            'audited': 'auditado por IA',
            'editing': 'en edición',
            'draft': 'en borrador',
            'pending': 'generándose',
        }.get(existing.status, existing.status)
        return False, (
            f"Ya existe un simulacro {status_label} para esta sesión. "
            f"Apruébalo, recházalo o publícalo antes de generar uno nuevo."
        )

    # Step 5 — Create Simulator in GENERATING state
    simulator = Simulator.objects.create(
        session=session,
        tutor=session.tutor,
        student=student,
        simulator_type='diagnostic',
        status='pending',
        generation_status='generating',
        generation_mode='ai_generated',
        context_reset=context_reset,
        title=f"Simulacro — {session.subject_ref.name if session.subject_ref else 'Sin materia'}",
        subject_ref=session.subject_ref,
        max_attempts=3,
    )

    # Step 6 — Build weak topics context (always empty after StudentWeakTopicProfile removal)
    weak_topics = []
    simulator.weak_topics_context = weak_topics
    simulator.save(update_fields=['weak_topics_context'])

    # Step 7 — Build prompts
    subject_agent_prompt = ''
    if simulator.subject_ref and getattr(simulator.subject_ref, 'agent_system_prompt', '').strip():
        subject_agent_prompt = simulator.subject_ref.agent_system_prompt.strip()

    system_prompt = build_system_prompt()
    if subject_agent_prompt:
        system_prompt = (
            system_prompt
            + "\n\n## SUBJECT-SPECIFIC DIRECTIVES (MANDATORY — override generic rules)\n"
            + subject_agent_prompt
        )

    tutor_context = instructions or getattr(session, 'tutor_ai_context', None)
    user_prompt = build_user_prompt(
        session, materials, weak_topics,
        tutor_context=tutor_context
    )
    simulator.generation_prompt = user_prompt
    simulator.save(update_fields=['generation_prompt'])

    # Step 8 — Dispatch to ai_proxy instead of calling AI directly
    internal_url = settings.AI_PROXY_INTERNAL_URL
    if not internal_url:
        simulator.generation_status = 'failed'
        simulator.generation_error = 'AI_PROXY_INTERNAL_URL not configured'
        simulator.save(update_fields=['generation_status', 'generation_error'])
        return False, "Error de configuración del servicio de IA. Contacta al administrador."

    django_public_url = settings.DJANGO_PUBLIC_URL
    if not django_public_url:
        simulator.generation_status = 'failed'
        simulator.generation_error = 'DJANGO_PUBLIC_URL not configured'
        simulator.save(update_fields=['generation_status', 'generation_error'])
        return False, "Error de configuración del servicio de IA. Contacta al administrador."

    callback_url = f"{django_public_url.rstrip('/')}/simulators/internal/generation-callback/"

    payload = {
        "job_id": f"gen-{simulator.pk}",
        "provider": "deepseek",
        "system_prompt": system_prompt,
        "user_prompt": user_prompt,
        "callback_url": callback_url,
    }

    ok, info = post_generation_job(payload)
    if ok:
        logger.info(
            "dispatch_simulator_generation: dispatched gen-%s to ai_proxy — %s",
            simulator.pk, info
        )
        return True, "Generación iniciada. Verás el progreso en tiempo real."

    logger.error(
        "dispatch_simulator_generation: failed to dispatch gen-%s: %s",
        simulator.pk, info
    )
    simulator.generation_status = 'failed'
    simulator.generation_error = 'No se pudo contactar al servicio de generación.'
    simulator.save(update_fields=['generation_status', 'generation_error'])
    return False, "Error al iniciar la generación. Intenta de nuevo."
