from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('academicTutoring', '0030_clear_latam_country_data'),
    ]

    operations = [
        migrations.DeleteModel(
            name='CountryConfig',
        ),
    ]
