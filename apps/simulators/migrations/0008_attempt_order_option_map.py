from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('simulators', '0007_add_audit_result'),
    ]

    operations = [
        migrations.AddField(
            model_name='simulatorattempt',
            name='question_order',
            field=models.JSONField(
                default=list,
                blank=True,
                verbose_name='Orden aleatorio de preguntas',
                help_text='Lista de PKs de SimulatorQuestion en orden aleatorio para este intento.'
            ),
        ),
        migrations.AddField(
            model_name='simulatorattempt',
            name='option_map',
            field=models.JSONField(
                default=dict,
                blank=True,
                verbose_name='Mapa de opciones shuffleadas',
                help_text=(
                    'Por pregunta PK (str): {"A": "C", "B": "A", "C": "D", "D": "B"} — '
                    'clave=letra visible al estudiante, valor=letra real en SimulatorQuestion.'
                )
            ),
        ),
    ]
