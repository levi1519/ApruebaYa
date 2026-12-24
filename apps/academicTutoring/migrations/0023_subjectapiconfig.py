# Generated manually for SubjectAPIConfig model

from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ('academicTutoring', '0022_alter_classsession_is_archived_and_more'),
        ('accounts', '0023_tutorprofile_linkedin_url'),
    ]

    operations = [
        migrations.CreateModel(
            name='SubjectAPIConfig',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('api_key', models.CharField(max_length=200, verbose_name='DeepSeek API Key', help_text='API key específica para esta área. Sobreescribe DEEPSEEK_API_KEY del entorno.')),
                ('model_name', models.CharField(default='deepseek-chat', max_length=100, verbose_name='Modelo', help_text='Modelo DeepSeek a usar. Default: deepseek-chat')),
                ('max_tokens', models.IntegerField(default=8192, verbose_name='Max tokens de salida')),
                ('is_active', models.BooleanField(default=True, verbose_name='Activo')),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('knowledge_area', models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name='api_config', to='accounts.knowledgearea', verbose_name='Área de conocimiento')),
            ],
            options={
                'verbose_name': 'Configuración API por Área',
                'verbose_name_plural': 'Configuraciones API por Área',
            },
        ),
    ]
