from django.contrib import admin

from .models import Simulator, SimulatorQuestion

SIMULATOR_QUESTION_INLINE_FIELDS = ['order', 'topic_tag', 'difficulty', 'statement', 'option_a', 'option_b', 'option_c', 'option_d', 'correct_option', 'explanation', 'is_active']


class SimulatorQuestionInline(admin.TabularInline):
    model = SimulatorQuestion
    extra = 0
    fields = SIMULATOR_QUESTION_INLINE_FIELDS
    readonly_fields = SIMULATOR_QUESTION_INLINE_FIELDS
    ordering = ['order']
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Simulator)
class SimulatorAdmin(admin.ModelAdmin):
    list_display = ['title', 'simulator_type', 'status', 'generation_status', 'student', 'tutor', 'question_count_display', 'created_at']
    list_filter = ['simulator_type', 'status', 'generation_status', 'created_at']
    search_fields = ['title', 'subject_ref__name', 'student__name', 'tutor__name']
    readonly_fields = [
        'generation_mode', 'context_reset', 'draft_question_count',
        'session', 'tutor', 'student',
        'simulator_type', 'status', 'generation_status',
        'title', 'subject_ref',
        'weak_topics_context',
        'generation_prompt', 'generation_error', 'audit_result', 'pending_audit_questions',
        'time_limit_per_question', 'max_attempts',
        'published_at', 'tutor_reviewed_at', 'tutor_feedback',
        'created_at', 'updated_at',
    ]
    inlines = [SimulatorQuestionInline]

    fieldsets = (
        ('Identificación', {
            'fields': ('title', 'subject_ref', 'simulator_type', 'generation_mode', 'session', 'tutor', 'student')
        }),
        ('Estado', {
            'fields': ('status', 'generation_status', 'draft_question_count', 'published_at', 'tutor_reviewed_at', 'tutor_feedback')
        }),
        ('Configuración', {
            'fields': ('time_limit_per_question', 'max_attempts')
        }),
        ('Registro de generación', {
            'fields': ('generation_prompt', 'generation_error', 'context_reset', 'weak_topics_context', 'audit_result', 'pending_audit_questions'),
            'classes': ('collapse',)
        }),
        ('Metadatos', {
            'fields': ('created_at', 'updated_at'),
            'classes': ('collapse',)
        }),
    )

    def has_add_permission(self, request):
        return False

    def question_count_display(self, obj):
        count = obj.questions.filter(is_active=True).count()
        return f'{count} preguntas'
    question_count_display.short_description = 'Preguntas'
