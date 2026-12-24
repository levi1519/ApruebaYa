from django.db import migrations


def clear_latam_countries(apps, schema_editor):
    """
    Eliminar todos los CountryConfig excepto Ecuador (EC).
    Ecuador se conserva porque el middleware lo requiere activamente.
    Si EC no existe, crearlo con los valores correctos para Ecuador MVP.
    """
    CountryConfig = apps.get_model('academicTutoring', 'CountryConfig')
    
    # Eliminar todos los países LATAM excepto Ecuador
    CountryConfig.objects.exclude(country_code='EC').delete()
    
    # Asegurar que Ecuador existe con configuración correcta para MVP
    CountryConfig.objects.update_or_create(
        country_code='EC',
        defaults={
            'country_name': 'Ecuador',
            'active': True,
            'geo_restricted': False,
        }
    )


def noop(apps, schema_editor):
    """No reverse — los datos LATAM no se restauran."""
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('academicTutoring', '0029_remove_sessionmaterial_chk_sessionmaterial_type_coherence_and_more'),
    ]

    operations = [
        migrations.RunPython(clear_latam_countries, noop),
    ]
