from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('academicTutoring', '0026_remove_servicearea'),
    ]

    operations = [
        migrations.DeleteModel(
            name='TutorLead',
        ),
    ]
