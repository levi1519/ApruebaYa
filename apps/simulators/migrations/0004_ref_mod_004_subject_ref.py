# Generated migration for REF-MOD-004: Simulator and StudentWeakTopicProfile subject_ref

from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ('accounts', '0026_ref_mod_004_subject_render_mode'),
        ('simulators', '0003_ref_constraints_indexes_3nf'),
    ]

    operations = [
        migrations.AddField(
            model_name='simulator',
            name='subject_ref',
            field=models.ForeignKey(
                blank=True,
                help_text='FK al catálogo de materias. Determina render_mode del frontend y el agent_system_prompt usado en la generación. El CharField subject se mantiene como fallback legacy.',
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name='simulators',
                to='accounts.subject',
                verbose_name='Materia (FK)'
            ),
        ),
        migrations.AddIndex(
            model_name='simulator',
            index=models.Index(fields=['subject_ref'], name='sim_subject_ref_idx'),
        ),
        migrations.AddField(
            model_name='studentweaktopicprofile',
            name='subject_ref',
            field=models.ForeignKey(
                blank=True,
                help_text='FK al catálogo de materias para joins eficientes. La unicidad sigue en (student, subject CharField, topic_tag).',
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name='weak_profiles',
                to='accounts.subject',
                verbose_name='Materia (FK)'
            ),
        ),
        migrations.AddIndex(
            model_name='studentweaktopicprofile',
            index=models.Index(
                fields=['student', 'subject_ref', 'cumulative_score_pct'],
                name='wp_std_subj_ref_score_idx'
            ),
        ),
    ]
