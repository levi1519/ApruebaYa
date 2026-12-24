from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('academicTutoring', '0033_remove_material_url_require_url_flag'),
    ]

    operations = [
        migrations.AddField(
            model_name='sessionmaterial',
            name='text_content',
            field=models.TextField(
                blank=True,
                null=True,
                verbose_name='Contenido extraído',
                help_text=(
                    'Texto extraído automáticamente del PDF al subir. '
                    'Usado por el generador de simuladores como contexto del LLM.'
                ),
            ),
        ),
    ]
