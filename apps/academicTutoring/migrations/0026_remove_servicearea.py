from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('academicTutoring', '0025_ref_mod_004_classsession_constraints'),
    ]

    operations = [
        migrations.DeleteModel(
            name='ServiceArea',
        ),
    ]
