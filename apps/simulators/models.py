from django.db import models
from django.db.models import Q
from django.db.models.signals import pre_delete
from django.dispatch import receiver
from django.conf import settings
from django.core.validators import MinValueValidator, MaxValueValidator
from django.core.exceptions import ValidationError


class Simulator(models.Model):
    """
    Simulador de preguntas asociado a una sesión de clase.

    Un tutor puede generar uno o más simuladores por sesión:
    - DIAGNOSTIC: antes de la clase, basado en el material subido por el estudiante
    - REINFORCEMENT: después de la clase, focalizado en temas débiles detectados

    El contenido (preguntas) se genera automáticamente via API de Anthropic,
    pero el tutor puede revisar y publicar antes de que el estudiante lo vea.
    """

    class SimulatorType(models.TextChoices):
        DIAGNOSTIC = 'diagnostic', 'Diagnóstico'
        REINFORCEMENT = 'reinforcement', 'Refuerzo'

    class Status(models.TextChoices):
        DRAFT = 'draft', 'Borrador'
        PENDING = 'pending', 'Pendiente de auditoría IA'
        AUDITED = 'audited', 'Auditado por IA, pendiente tutor'
        EDITING = 'editing', 'En edición por tutor'
        APPROVED = 'approved', 'Aprobado por tutor'
        REJECTED = 'rejected', 'Rechazado por tutor'
        CLOSED = 'closed', 'Cerrado'
        # Legacy — mantener para compatibilidad con datos existentes
        PUBLISHED = 'published', 'Publicado (legacy)'
        PENDING_APPROVAL = 'pending_approval', 'Pendiente de aprobación (legacy)'

    class GenerationStatus(models.TextChoices):
        PENDING = 'pending', 'Pendiente'
        GENERATING = 'generating', 'Generando...'
        DONE = 'done', 'Listo'
        FAILED = 'failed', 'Error al generar'

    class GenerationMode(models.TextChoices):
        AI_GENERATED = 'ai_generated', 'Generado por IA'
        MANUAL = 'manual', 'Creado manualmente por tutor'

    generation_mode = models.CharField(max_length=20, choices=GenerationMode.choices, default=GenerationMode.AI_GENERATED, verbose_name='Modo de generación')

    context_reset = models.BooleanField(
        default=False, verbose_name='Limpieza de contexto',
        help_text='Cuando True, la siguiente generación IA ignora simulacros anteriores de esta sesión',
    )

    draft_question_count = models.PositiveIntegerField(
        default=0, verbose_name='Contador de preguntas en borrador',
        help_text='Número de preguntas guardadas en simulacros manuales en construcción',
    )

    session = models.ForeignKey('academicTutoring.ClassSession', on_delete=models.CASCADE, related_name='simulators', verbose_name='Sesión de clase')
    tutor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='created_simulators', limit_choices_to={'user_type': 'tutor'}, verbose_name='Tutor que lo generó')
    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='assigned_simulators', limit_choices_to={'user_type': 'client'}, verbose_name='Estudiante asignado')

    parent_simulator = models.ForeignKey(
        'self', on_delete=models.CASCADE, null=True, blank=True, related_name='reinforcements', verbose_name='Simulador padre (diagnóstico)',
        help_text='Si es un refuerzo, apunta al simulador diagnóstico original',
    )
    simulator_type = models.CharField(max_length=20, choices=SimulatorType.choices, default=SimulatorType.DIAGNOSTIC, verbose_name='Tipo de simulador')
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT, verbose_name='Estado')
    generation_status = models.CharField(max_length=20, choices=GenerationStatus.choices, default=GenerationStatus.PENDING, verbose_name='Estado de generación')

    title = models.CharField(
        max_length=200, verbose_name='Título',
        help_text='Ej: Diagnóstico — Cálculo diferencial',
    )
    subject_ref = models.ForeignKey(
        'accounts.Subject', on_delete=models.SET_NULL, null=True, blank=True, related_name='simulators', verbose_name='Materia (FK)',
        help_text=(
            'FK al catálogo de materias. Determina el agent_system_prompt '
            'usado en la generación. El CharField subject se mantiene '
            'como fallback legacy.'
        ),
    )

    # Temas débiles detectados en intentos anteriores — se pasan al prompt de re-generación
    weak_topics_context = models.JSONField(
        default=list, blank=True, verbose_name='Temas débiles detectados',
        help_text='Lista de temas en que el estudiante falló en simuladores previos',
    )

    # Prompt usado para la generación (para debugging y auditoría)
    generation_prompt = models.TextField(blank=True, null=True, verbose_name='Prompt enviado al LLM')
    generation_error = models.TextField(blank=True, null=True, verbose_name='Error de generación si falló')
    audit_result = models.JSONField(
        blank=True, null=True, verbose_name='Resultado de auditoría',
        help_text=(
            'Reporte del auditor DeepSeek. Estructura: '
            '{"passed": bool, "modifications_count": int, '
            '"issues_found": [...], "summary": str}'
        ),
    )

    pending_audit_questions = models.JSONField(
        null=True, blank=True, verbose_name='Preguntas pendientes de auditoría',
        help_text=(
            'Almacena temporalmente las preguntas validadas (pre-auditoría) '
            'entre la finalización de Stage 1 (generación) y Stage 2 (auditoría). '
            'Se limpia (None) cuando la auditoría finaliza.'
        ),
    )

    # Tiempo límite por pregunta en segundos (0 = sin límite)
    time_limit_per_question = models.PositiveIntegerField(
        default=0, verbose_name='Tiempo límite por pregunta (segundos)',
        help_text='0 significa sin límite de tiempo',
    )

    # Cuántos intentos puede hacer el estudiante
    max_attempts = models.PositiveIntegerField(default=3, validators=[MinValueValidator(1)], verbose_name='Intentos máximos permitidos')

    published_at = models.DateTimeField(blank=True, null=True, verbose_name='Publicado el')
    tutor_reviewed_at = models.DateTimeField(blank=True, null=True, verbose_name='Revisado por tutor el')
    tutor_feedback = models.TextField(
        blank=True, null=True, verbose_name='Comentario del tutor',
        help_text='Visible al estudiante si el simulacro es rechazado',
    )
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='Fecha de creación')
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Simulador'
        verbose_name_plural = 'Simuladores'
        ordering = ['-created_at']
        constraints = [
            models.CheckConstraint(
                condition=Q(status__in=[
                    'draft', 'pending', 'audited', 'editing',
                    'approved', 'rejected', 'closed',
                    'published', 'pending_approval',  # legacy
                ]),
                name='chk_sim_status_valid',
            ),
            models.CheckConstraint(
                condition=Q(generation_mode__in=['ai_generated', 'manual']),
                name='chk_sim_generation_mode_valid',
            ),
            models.CheckConstraint(
                condition=Q(simulator_type__in=['diagnostic', 'reinforcement']),
                name='chk_sim_type_valid',
            ),
            models.CheckConstraint(
                condition=Q(generation_status__in=['pending', 'generating', 'done', 'failed']),
                name='chk_sim_gen_status_valid',
            ),
            models.CheckConstraint(
                condition=Q(max_attempts__gte=1),
                name='chk_sim_max_attempts_pos',
            ),
        ]
        indexes = [
            models.Index(fields=['student', 'status'],         name='sim_student_status_idx'),
            models.Index(fields=['student', 'simulator_type'], name='sim_student_type_idx'),
            models.Index(fields=['session', 'simulator_type'], name='sim_session_type_idx'),
            models.Index(fields=['session', 'student'],        name='sim_session_student_idx'),
            models.Index(fields=['generation_status'],         name='sim_gen_status_idx'),
            models.Index(fields=['subject_ref'],               name='sim_subject_ref_idx'),
        ]

    def __str__(self):
        return f"{self.title} ({self.get_simulator_type_display()}) — {self.student.name}"

    def clean(self):
        if self.session.tutor != self.tutor:
            raise ValidationError(
                'El tutor del simulador debe coincidir con el tutor de la sesión.'
            )
        if self.session.client != self.student:
            raise ValidationError(
                'El estudiante del simulador debe coincidir con el cliente de la sesión.'
            )

    @property
    def question_count(self):
        return self.questions.count()

    @property
    def student_can_attempt(self):
        return self.status == self.Status.APPROVED


class SimulatorQuestion(models.Model):
    """
    Pregunta individual de un simulador.

    Generada automáticamente por el LLM, pero puede ser editada
    o eliminada por el tutor antes de publicar el simulador.

    Cada pregunta tiene exactamente 4 opciones (A, B, C, D)
    y un identificador de tema para poder calcular el desempeño
    por área de conocimiento.
    """

    class DifficultyLevel(models.TextChoices):
        LOW = 'low', 'Baja'
        MEDIUM = 'medium', 'Media'
        HIGH = 'high', 'Alta'

    simulator = models.ForeignKey(Simulator, on_delete=models.CASCADE, related_name='questions', verbose_name='Simulador')

    order = models.PositiveIntegerField(default=0, verbose_name='Orden de aparición')

    # Tema al que pertenece esta pregunta (para análisis de desempeño por área)
    topic_tag = models.CharField(
        max_length=100, verbose_name='Tema',
        help_text='Ej: "derivadas implícitas", "herencia en POO", "balance de masas"',
    )

    difficulty = models.CharField(max_length=10, choices=DifficultyLevel.choices, default=DifficultyLevel.MEDIUM, verbose_name='Dificultad')

    statement = models.TextField(verbose_name='Enunciado de la pregunta')

    # Las 4 opciones de respuesta
    option_a = models.TextField(verbose_name='Opción A')
    option_b = models.TextField(verbose_name='Opción B')
    option_c = models.TextField(verbose_name='Opción C')
    option_d = models.TextField(verbose_name='Opción D')

    CORRECT_CHOICES = [('A', 'A'), ('B', 'B'), ('C', 'C'), ('D', 'D')]
    correct_option = models.CharField(max_length=1, choices=CORRECT_CHOICES, verbose_name='Opción correcta')

    # Explicación que se muestra al estudiante después de responder
    explanation = models.TextField(blank=True, null=True, verbose_name='Explicación de la respuesta correcta')

    # Flag por si el tutor quiere ocultar una pregunta mal generada
    is_active = models.BooleanField(default=True, verbose_name='Activa')

    image = models.ImageField(
        upload_to='simulator_questions/%Y/%m/', null=True, blank=True, verbose_name='Imagen de apoyo',
        help_text='Imagen opcional que acompaña la pregunta. Se almacena en S3.',
    )

    option_a_image = models.ImageField(
        upload_to='simulator_questions/%Y/%m/', null=True, blank=True, verbose_name='Imagen Opción A',
        help_text='Imagen opcional para la opción A. El texto sigue siendo obligatorio. Se almacena en S3.',
    )
    option_b_image = models.ImageField(
        upload_to='simulator_questions/%Y/%m/', null=True, blank=True, verbose_name='Imagen Opción B',
        help_text='Imagen opcional para la opción B. El texto sigue siendo obligatorio. Se almacena en S3.',
    )
    option_c_image = models.ImageField(
        upload_to='simulator_questions/%Y/%m/', null=True, blank=True, verbose_name='Imagen Opción C',
        help_text='Imagen opcional para la opción C. El texto sigue siendo obligatorio. Se almacena en S3.',
    )
    option_d_image = models.ImageField(
        upload_to='simulator_questions/%Y/%m/', null=True, blank=True, verbose_name='Imagen Opción D',
        help_text='Imagen opcional para la opción D. El texto sigue siendo obligatorio. Se almacena en S3.',
    )

    created_at = models.DateTimeField(auto_now_add=True, verbose_name='Fecha de creación')

    class Meta:
        verbose_name = 'Pregunta del simulador'
        verbose_name_plural = 'Preguntas del simulador'
        ordering = ['simulator', 'order']
        unique_together = [['simulator', 'order']]
        constraints = [
            models.CheckConstraint(
                condition=Q(difficulty__in=['low', 'medium', 'high']),
                name='chk_simq_difficulty_valid',
            ),
            models.CheckConstraint(
                condition=Q(correct_option__in=['A', 'B', 'C', 'D']),
                name='chk_simq_correct_opt_valid',
            ),
        ]
        indexes = [
            models.Index(fields=['simulator', 'is_active'], name='simq_sim_active_idx'),
            models.Index(fields=['topic_tag'],              name='simq_topic_tag_idx'),
            models.Index(fields=['difficulty'],             name='simq_difficulty_idx'),
        ]

    def __str__(self):
        return f"P{self.order}: {self.statement[:60]}..."


QUESTION_IMAGE_FIELDS = ['image', 'option_a_image', 'option_b_image', 'option_c_image', 'option_d_image']


@receiver(pre_delete, sender=SimulatorQuestion, dispatch_uid='simq_delete_images')
def delete_question_images(sender, instance, **kwargs):
    """
    Borra de S3 las imágenes de la pregunta al eliminarla.

    Es un signal (no un override de delete()) porque los borrados por
    queryset y por CASCADE desde Simulator no invocan Model.delete(),
    pero sí emiten pre_delete por cada instancia.
    """
    for field_name in QUESTION_IMAGE_FIELDS:
        field = getattr(instance, field_name, None)
        if field:
            field.delete(save=False)


class SimulatorAttempt(models.Model):
    """
    Intento completo de un estudiante en un simulador.

    Un intento agrupa todas las respuestas de una sola sesión de juego.
    Se crea cuando el estudiante inicia el simulador y se cierra
    cuando lo termina o se agota el tiempo.

    El campo `performance_by_topic` es el insumo clave para generar
    simuladores de refuerzo adaptativos: contiene el porcentaje de
    aciertos por tema.
    """

    class AttemptStatus(models.TextChoices):
        IN_PROGRESS = 'in_progress', 'En progreso'
        COMPLETED = 'completed', 'Completado'

    simulator = models.ForeignKey(Simulator, on_delete=models.CASCADE, related_name='attempts', verbose_name='Simulador')
    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='simulator_attempts', limit_choices_to={'user_type': 'client'}, verbose_name='Estudiante')

    attempt_number = models.PositiveIntegerField(
        verbose_name='Número de intento',
        help_text='1 para el primero, 2 para el segundo, etc.',
    )

    status = models.CharField(max_length=20, choices=AttemptStatus.choices, default=AttemptStatus.IN_PROGRESS, verbose_name='Estado del intento')

    # Puntaje final: porcentaje de aciertos (0.0 a 100.0)
    score = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True, validators=[MinValueValidator(0), MaxValueValidator(100)], verbose_name='Puntaje (%)')

    # Total de preguntas correctas e incorrectas
    correct_count = models.PositiveIntegerField(default=0, verbose_name='Respuestas correctas')
    incorrect_count = models.PositiveIntegerField(default=0, verbose_name='Respuestas incorrectas')
    unanswered_count = models.PositiveIntegerField(default=0, verbose_name='Sin responder')

    # Tiempo total que tardó el estudiante (en segundos)
    total_time_seconds = models.PositiveIntegerField(default=0, verbose_name='Tiempo total (segundos)')

    # Desempeño desglosado por tema — alimenta la generación de simuladores adaptativos
    # Estructura: {"derivadas implícitas": {"correct": 1, "total": 3, "pct": 33.3}, ...}
    performance_by_topic = models.JSONField(
        default=dict, blank=True, verbose_name='Desempeño por tema',
        help_text='Calculado automáticamente al finalizar el intento',
    )

    question_order = models.JSONField(
        default=list, blank=True, verbose_name='Orden aleatorio de preguntas',
        help_text='Lista de PKs de SimulatorQuestion en orden aleatorio para este intento.',
    )
    option_map = models.JSONField(
        default=dict, blank=True, verbose_name='Mapa de opciones shuffleadas',
        help_text=(
            'Por pregunta PK (str): {"A": "C", "B": "A", "C": "D", "D": "B"} — '
            'clave=letra visible al estudiante, valor=letra real en SimulatorQuestion.'
        ),
    )

    started_at = models.DateTimeField(auto_now_add=True, verbose_name='Inicio')
    finished_at = models.DateTimeField(null=True, blank=True, verbose_name='Fin')

    # Set on the diagnostic attempt whose reinforcement was completed at 100%
    # (the reinforcement row is hard-deleted, so this is the surviving trace).
    reinforcement_resolved_at = models.DateTimeField(null=True, blank=True, verbose_name='Refuerzo resuelto el')

    class Meta:
        verbose_name = 'Intento de simulador'
        verbose_name_plural = 'Intentos de simulador'
        ordering = ['-started_at']
        unique_together = [['simulator', 'student', 'attempt_number']]
        constraints = [
            models.CheckConstraint(
                condition=Q(status__in=['in_progress', 'completed']),
                name='chk_simattempt_status_valid',
            ),
            models.CheckConstraint(
                condition=Q(score__isnull=True) | Q(score__gte=0, score__lte=100),
                name='chk_simattempt_score_range',
            ),
            models.CheckConstraint(
                condition=Q(attempt_number__gte=1),
                name='chk_simattempt_attempt_pos',
            ),
        ]
        indexes = [
            models.Index(fields=['student', 'status'],    name='simattempt_std_status_idx'),
            models.Index(fields=['simulator', 'status'],  name='simattempt_sim_status_idx'),
            models.Index(fields=['started_at'],           name='simattempt_started_idx'),
        ]

    def __str__(self):
        score_display = self.score if self.score is not None else 'en progreso'
        suffix = '%' if self.score is not None else ''
        return (
            f"Intento #{self.attempt_number} de {self.student.name} "
            f"en '{self.simulator.title}' — {score_display}{suffix}"
        )

    def calculate_score(self):
        """
        Calcula y guarda el puntaje final + desempeño por tema.
        Llamar este método al finalizar el intento.
        """
        responses = self.responses.select_related('question').all()
        total = responses.count()

        if total == 0:
            return

        correct = sum(1 for r in responses if r.is_correct)
        incorrect = sum(1 for r in responses if not r.is_correct and r.selected_option)
        unanswered = sum(1 for r in responses if not r.selected_option)

        self.correct_count = correct
        self.incorrect_count = incorrect
        self.unanswered_count = unanswered
        self.score = round((correct / total) * 100, 2)

        # Desempeño por tema
        topic_stats = {}
        for r in responses:
            topic = r.question.topic_tag
            if topic not in topic_stats:
                topic_stats[topic] = {'correct': 0, 'total': 0}
            topic_stats[topic]['total'] += 1
            if r.is_correct:
                topic_stats[topic]['correct'] += 1

        self.performance_by_topic = {
            topic: {
                'correct': stats['correct'],
                'total': stats['total'],
                'pct': round((stats['correct'] / stats['total']) * 100, 1)
            }
            for topic, stats in topic_stats.items()
        }

        self.save(update_fields=[
            'score', 'correct_count', 'incorrect_count',
            'unanswered_count', 'performance_by_topic'
        ])

    @property
    def weak_topics(self):
        """
        Devuelve lista de temas donde hubo al menos una respuesta incorrecta.
        Se usa como insumo para generar simuladores de refuerzo.
        """
        return [
            topic
            for topic, stats in self.performance_by_topic.items()
            if stats.get('correct', 0) < stats.get('total', 0)
        ]


class SimulatorResponse(models.Model):
    """
    Respuesta individual de un estudiante a una pregunta específica.

    Es el registro más granular del sistema: una fila por pregunta
    por intento. Permite reconstruir exactamente qué respondió
    el estudiante, en cuánto tiempo y si fue correcto.
    """

    attempt = models.ForeignKey(SimulatorAttempt, on_delete=models.CASCADE, related_name='responses', verbose_name='Intento')
    question = models.ForeignKey(SimulatorQuestion, on_delete=models.CASCADE, related_name='responses', verbose_name='Pregunta')

    # La opción que seleccionó (null si no respondió)
    selected_option = models.CharField(max_length=1, choices=[('A', 'A'), ('B', 'B'), ('C', 'C'), ('D', 'D')], null=True, blank=True, verbose_name='Opción seleccionada')

    is_correct = models.BooleanField(default=False, verbose_name='Es correcta')

    # Tiempo que tardó en responder esta pregunta específica (en segundos)
    time_spent_seconds = models.PositiveIntegerField(default=0, verbose_name='Tiempo en esta pregunta (segundos)')

    answered_at = models.DateTimeField(auto_now_add=True, verbose_name='Respondida el')

    class Meta:
        verbose_name = 'Respuesta del simulador'
        verbose_name_plural = 'Respuestas del simulador'
        unique_together = [['attempt', 'question']]
        ordering = ['question__order']
        constraints = [
            models.CheckConstraint(
                condition=Q(selected_option__isnull=True) | Q(selected_option__in=['A', 'B', 'C', 'D']),
                name='chk_simresp_opt_valid',
            ),
        ]
        indexes = [
            models.Index(fields=['attempt', 'is_correct'], name='simresp_attempt_correct_idx'),
            models.Index(fields=['question'],              name='simresp_question_idx'),
        ]

    def __str__(self):
        status = "correcta" if self.is_correct else "incorrecta"
        return (
            f"Respuesta {status}: {self.attempt.student.name} "
            f"eligió {self.selected_option or 'nada'} en P{self.question.order}"
        )

    def save(self, *args, **kwargs):
        """Auto-calcula is_correct al guardar."""
        if self.selected_option:
            # Eliminar cache de FK para forzar lectura fresca de DB,
            # evitando comparar contra un SimulatorQuestion stale
            # (p.ej. cacheado en update_or_create con instancia desactualizada).
            self._state.fields_cache.pop('question', None)
            self.is_correct = (self.selected_option == self.question.correct_option)
        else:
            self.is_correct = False
        # Defender contra update_or_create: su rama UPDATE pasa
        # update_fields con solo los campos de 'defaults', sin incluir
        # is_correct, por lo que el valor recalculado nunca se persiste.
        update_fields = kwargs.get('update_fields')
        if update_fields is not None and 'is_correct' not in update_fields:
            kwargs['update_fields'] = list(update_fields) + ['is_correct']
        super().save(*args, **kwargs)