from django.db import migrations, models
from django.db.models import Q


class Migration(migrations.Migration):

    dependencies = [
        ('simulators', '0002_simulator_approval_fields'),
    ]

    operations = [
        # Simulator constraints
        migrations.AddConstraint(
            model_name='simulator',
            constraint=models.CheckConstraint(
                check=Q(status__in=[
                    'draft', 'published', 'pending_approval',
                    'approved', 'rejected', 'closed'
                ]),
                name='chk_sim_status_valid',
            ),
        ),
        migrations.AddConstraint(
            model_name='simulator',
            constraint=models.CheckConstraint(
                check=Q(simulator_type__in=['diagnostic', 'reinforcement']),
                name='chk_sim_type_valid',
            ),
        ),
        migrations.AddConstraint(
            model_name='simulator',
            constraint=models.CheckConstraint(
                check=Q(generation_status__in=['pending', 'generating', 'done', 'failed']),
                name='chk_sim_gen_status_valid',
            ),
        ),
        migrations.AddConstraint(
            model_name='simulator',
            constraint=models.CheckConstraint(
                check=Q(max_attempts__gte=1),
                name='chk_sim_max_attempts_pos',
            ),
        ),
        # Simulator indexes
        migrations.AddIndex(
            model_name='simulator',
            index=models.Index(fields=['student', 'status'], name='sim_student_status_idx'),
        ),
        migrations.AddIndex(
            model_name='simulator',
            index=models.Index(fields=['student', 'simulator_type'], name='sim_student_type_idx'),
        ),
        migrations.AddIndex(
            model_name='simulator',
            index=models.Index(fields=['session', 'simulator_type'], name='sim_session_type_idx'),
        ),
        migrations.AddIndex(
            model_name='simulator',
            index=models.Index(fields=['session', 'student'], name='sim_session_student_idx'),
        ),
        migrations.AddIndex(
            model_name='simulator',
            index=models.Index(fields=['generation_status'], name='sim_gen_status_idx'),
        ),
        # SimulatorQuestion constraints
        migrations.AddConstraint(
            model_name='simulatorquestion',
            constraint=models.CheckConstraint(
                check=Q(difficulty__in=['low', 'medium', 'high']),
                name='chk_simq_difficulty_valid',
            ),
        ),
        migrations.AddConstraint(
            model_name='simulatorquestion',
            constraint=models.CheckConstraint(
                check=Q(correct_option__in=['A', 'B', 'C', 'D']),
                name='chk_simq_correct_opt_valid',
            ),
        ),
        # SimulatorQuestion indexes
        migrations.AddIndex(
            model_name='simulatorquestion',
            index=models.Index(fields=['simulator', 'is_active'], name='simq_sim_active_idx'),
        ),
        migrations.AddIndex(
            model_name='simulatorquestion',
            index=models.Index(fields=['topic_tag'], name='simq_topic_tag_idx'),
        ),
        migrations.AddIndex(
            model_name='simulatorquestion',
            index=models.Index(fields=['difficulty'], name='simq_difficulty_idx'),
        ),
        # SimulatorAttempt constraints
        migrations.AddConstraint(
            model_name='simulatorattempt',
            constraint=models.CheckConstraint(
                check=Q(status__in=['in_progress', 'completed', 'abandoned']),
                name='chk_simattempt_status_valid',
            ),
        ),
        migrations.AddConstraint(
            model_name='simulatorattempt',
            constraint=models.CheckConstraint(
                check=Q(score__isnull=True) | Q(score__gte=0, score__lte=100),
                name='chk_simattempt_score_range',
            ),
        ),
        migrations.AddConstraint(
            model_name='simulatorattempt',
            constraint=models.CheckConstraint(
                check=Q(attempt_number__gte=1),
                name='chk_simattempt_attempt_pos',
            ),
        ),
        # SimulatorAttempt indexes
        migrations.AddIndex(
            model_name='simulatorattempt',
            index=models.Index(fields=['student', 'status'], name='simattempt_std_status_idx'),
        ),
        migrations.AddIndex(
            model_name='simulatorattempt',
            index=models.Index(fields=['simulator', 'status'], name='simattempt_sim_status_idx'),
        ),
        migrations.AddIndex(
            model_name='simulatorattempt',
            index=models.Index(fields=['started_at'], name='simattempt_started_idx'),
        ),
        # SimulatorResponse constraint
        migrations.AddConstraint(
            model_name='simulatorresponse',
            constraint=models.CheckConstraint(
                check=Q(selected_option__isnull=True) | Q(selected_option__in=['A', 'B', 'C', 'D']),
                name='chk_simresp_opt_valid',
            ),
        ),
        # SimulatorResponse indexes
        migrations.AddIndex(
            model_name='simulatorresponse',
            index=models.Index(fields=['attempt', 'is_correct'], name='simresp_attempt_correct_idx'),
        ),
        migrations.AddIndex(
            model_name='simulatorresponse',
            index=models.Index(fields=['question'], name='simresp_question_idx'),
        ),
        # StudentWeakTopicProfile constraint
        migrations.AddConstraint(
            model_name='studentweaktopicprofile',
            constraint=models.CheckConstraint(
                check=Q(cumulative_score_pct__gte=0) & Q(cumulative_score_pct__lte=100),
                name='chk_weakprofile_score_range',
            ),
        ),
        # StudentWeakTopicProfile indexes
        migrations.AddIndex(
            model_name='studentweaktopicprofile',
            index=models.Index(
                fields=['student', 'cumulative_score_pct'],
                name='weakprofile_std_score_idx',
            ),
        ),
        migrations.AddIndex(
            model_name='studentweaktopicprofile',
            index=models.Index(
                fields=['subject', 'topic_tag'],
                name='weakprofile_subj_topic_idx',
            ),
        ),
        migrations.AddIndex(
            model_name='studentweaktopicprofile',
            index=models.Index(
                fields=['student', 'subject', 'cumulative_score_pct'],
                name='weakprofile_std_subj_score_idx',
            ),
        ),
    ]
