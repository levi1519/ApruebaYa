# Generated migration for REF-MOD-004: Subject render_mode and agent_system_prompt
# Manual migration with data loading function

from django.db import migrations, models
import django.db.models.deletion
from django.utils.text import slugify


def load_fixed_subject_catalog(apps, schema_editor):
    """
    Loads the immutable subject catalog for SubjectSupport LATAM MVP.
    19 subjects across 5 knowledge areas.

    Uses update_or_create keyed on slug (not name) because:
    - slug is the canonical unique key derived from name
    - pre-existing records may have name encoding/casing divergence
    - update_or_create is fully idempotent: safe to re-run at any time
    - existing render_mode and knowledge_area are corrected if wrong
    """
    from django.utils.text import slugify

    KnowledgeArea = apps.get_model('accounts', 'KnowledgeArea')
    Subject       = apps.get_model('accounts', 'Subject')

    CATALOG = {
        'Ciencias Exactas y Matemáticas': [
            ('Matemáticas Generales',       'latex'),
            ('Álgebra Lineal',              'latex'),
            ('Cálculo Diferencial',         'latex'),
            ('Cálculo Integral',            'latex'),
            ('Estadística y Probabilidad',  'latex'),
            ('Matemática Discreta',         'latex'),
        ],
        'Ciencias Naturales': [
            ('Física General',   'latex'),
            ('Química General',  'mixed'),
            ('Química Orgánica', 'mixed'),
            ('Biología General', 'plain'),
        ],
        'Ingeniería y Computación': [
            ('Programación Orientada a Objetos',  'code'),
            ('Estructuras de Datos y Algoritmos', 'code'),
            ('Bases de Datos',                    'code'),
        ],
        'Ciencias Económico-Administrativas': [
            ('Contabilidad General',       'plain'),
            ('Economía General',           'plain'),
            ('Administración de Empresas', 'plain'),
        ],
        'Ciencias Biomédicas': [
            ('Anatomía Humana',   'plain'),
            ('Fisiología Humana', 'plain'),
            ('Bioquímica',        'mixed'),
        ],
    }

    for area_name, subjects in CATALOG.items():
        area_slug = slugify(area_name)
        area, _ = KnowledgeArea.objects.update_or_create(
            slug=area_slug,
            defaults={'name': area_name},
        )
        for subject_name, render_mode in subjects:
            subject_slug = slugify(subject_name)
            Subject.objects.update_or_create(
                slug=subject_slug,
                defaults={
                    'name':           subject_name,
                    'knowledge_area': area,
                    'render_mode':    render_mode,
                },
            )


def reverse_fixed_catalog(apps, schema_editor):
    """
    Reverse: no-op.
    The catalog is immutable; removing it would break FK references.
    """
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('accounts', '0025_ref_constraints_indexes_3nf'),
    ]

    operations = [
        migrations.AddField(
            model_name='subject',
            name='render_mode',
            field=models.CharField(
                choices=[('plain', 'Texto plano'), ('latex', 'LaTeX / Matemáticas'), 
                         ('code', 'Código / Programación'), ('mixed', 'Mixto (LaTeX + Código)')],
                default='plain',
                help_text='Controla qué renderer activa el simulador: plain=ninguno, latex=MathJax, code=Prism.js, mixed=ambos.',
                max_length=10,
                verbose_name='Modo de renderizado'
            ),
        ),
        migrations.AddField(
            model_name='subject',
            name='agent_system_prompt',
            field=models.TextField(
                blank=True,
                default='',
                help_text='Override del SYSTEM_PROMPT base para generación de simulacros. Vacío = usa el prompt global definido en ai_generator.py. Permite especializar el agente por materia (ej: instrucciones LaTeX, convenciones de código, terminología específica).',
                verbose_name='System prompt del agente (override)'
            ),
        ),
        migrations.AddConstraint(
            model_name='subject',
            constraint=models.CheckConstraint(
                check=models.Q(('render_mode__in', ['plain', 'latex', 'code', 'mixed'])),
                name='chk_subject_render_mode_valid'
            ),
        ),
        migrations.RunPython(
            load_fixed_subject_catalog,
            reverse_code=reverse_fixed_catalog,
        ),
    ]
