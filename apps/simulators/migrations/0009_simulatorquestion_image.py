from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('simulators', '0008_attempt_order_option_map'),
    ]

    operations = [
        migrations.AddField(
            model_name='simulatorquestion',
            name='image',
            field=models.ImageField(
                upload_to='simulator_questions/%Y/%m/',
                null=True,
                blank=True,
                verbose_name='Imagen de apoyo',
                help_text='Imagen opcional que acompaña la pregunta. Se almacena en S3.',
            ),
        ),
    ]
