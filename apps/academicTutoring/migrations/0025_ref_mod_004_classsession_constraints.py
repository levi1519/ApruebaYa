# Generated migration for REF-MOD-004: ClassSession constraints and subject_ref

from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ('accounts', '0026_ref_mod_004_subject_render_mode'),
        ('academicTutoring', '0024_ref_constraints_indexes_3nf'),
    ]

    operations = [
        migrations.AddField(
            model_name='classsession',
            name='subject_ref',
            field=models.ForeignKey(
                blank=True,
                help_text='FK al catálogo de materias. Coexiste con el CharField subject como fallback legacy. Úsese subject_ref para toda lógica nueva.',
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name='class_sessions',
                to='accounts.subject',
                verbose_name='Materia (FK)'
            ),
        ),
        migrations.AddConstraint(
            model_name='classsession',
            constraint=models.UniqueConstraint(
                condition=models.Q(('status__in', ['pending', 'confirmed'])),
                fields=['tutor', 'scheduled_date', 'scheduled_time'],
                name='uq_classsession_tutor_no_overlap'
            ),
        ),
        migrations.AddConstraint(
            model_name='classsession',
            constraint=models.CheckConstraint(
                check=models.Q(('meeting_platform__in', ['google_meet', 'zoom', 'custom'])),
                name='chk_classsession_meeting_platform_valid'
            ),
        ),
        migrations.AddConstraint(
            model_name='sessionmaterial',
            constraint=models.CheckConstraint(
                check=(
                    models.Q(('type', 'url'), ('url__isnull', False)) |
                    models.Q(('type', 'file'), ('file__gt', ''))
                ),
                name='chk_sessionmaterial_type_coherence'
            ),
        ),
        migrations.AddConstraint(
            model_name='subjectapiconfig',
            constraint=models.CheckConstraint(
                check=models.Q(('api_key__gt', '')),
                name='chk_subjectapiconfig_api_key_nonempty'
            ),
        ),
    ]
