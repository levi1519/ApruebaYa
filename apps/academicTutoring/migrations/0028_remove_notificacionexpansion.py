from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('academicTutoring', '0027_remove_tutorlead'),
    ]

    operations = [
        migrations.DeleteModel(
            name='NotificacionExpansion',
        ),
    ]
