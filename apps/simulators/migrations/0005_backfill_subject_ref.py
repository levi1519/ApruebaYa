from django.db import migrations


def backfill_subject_ref(apps, schema_editor):
    Simulator = apps.get_model('simulators', 'Simulator')
    WeakProfile = apps.get_model('simulators', 'StudentWeakTopicProfile')
    Subject = apps.get_model('accounts', 'Subject')

    subject_cache = {}

    def get_subject(name):
        if name not in subject_cache:
            try:
                subject_cache[name] = Subject.objects.get(name=name)
            except Subject.DoesNotExist:
                subject_cache[name] = None
        return subject_cache[name]

    updated_sim = 0
    for sim in Simulator.objects.filter(subject_ref__isnull=True):
        subj = get_subject(sim.subject)
        if subj:
            sim.subject_ref = subj
            sim.save(update_fields=['subject_ref'])
            updated_sim += 1

    updated_wp = 0
    for wp in WeakProfile.objects.filter(subject_ref__isnull=True):
        subj = get_subject(wp.subject)
        if subj:
            wp.subject_ref = subj
            wp.save(update_fields=['subject_ref'])
            updated_wp += 1

    print(f'  Backfill: {updated_sim} Simulators, {updated_wp} WeakProfiles actualizados')


def reverse_backfill(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('simulators', '0004_ref_mod_004_subject_ref'),
        ('accounts', '0001_initial'),
    ]

    operations = [
        migrations.RunPython(backfill_subject_ref, reverse_backfill),
    ]
