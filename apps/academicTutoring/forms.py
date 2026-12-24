import os

from django import forms
from django.utils import timezone

from .models import ClassSession, AvailabilitySlot, PlatformConfig
from .services.availability_service import get_available_slots, validate_session_against_availability


class SessionRequestForm(forms.ModelForm):
    """
    Formulario para que el estudiante solicite sesión con un tutor.
    Los slots se seleccionan desde AvailabilitySlot (concrete date + time).
    """

    availability_slot = forms.ModelChoiceField(
        queryset=AvailabilitySlot.objects.none(),
        required=True,
        empty_label='-- Elige un horario disponible --',
        widget=forms.HiddenInput(),
        label='Horario disponible del tutor',
        error_messages={'required': 'Por favor selecciona un horario.'},
    )

    slot_date = forms.DateField(
        widget=forms.HiddenInput(),
        required=True,
        error_messages={'required': 'Debes seleccionar una fecha disponible.'},
    )

    availability_slot_display = forms.CharField(
        required=False,
        disabled=True,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'readonly': 'readonly',
        }),
        label='Horario disponible del tutor',
        help_text='Se determina automáticamente según la fecha seleccionada.',
    )

    duration = forms.IntegerField(
        required=False,
        disabled=True,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'readonly': 'readonly',
        }),
        label='Duración (minutos)',
        help_text='Se calcula automáticamente según el horario seleccionado.',
    )

    def __init__(self, *args, tutor=None, **kwargs):
        self.tutor = kwargs.pop('tutor', tutor)
        super().__init__(*args, **kwargs)

        if self.tutor:
            available = get_available_slots(tutor)
            now_time = timezone.localtime().time()
            today = timezone.localdate()
            for slot in available:
                slot.is_expired = (slot.slot_date == today and slot.start_time < now_time)
            self.fields['availability_slot'].queryset = available
            self.fields['availability_slot'].label_from_instance = lambda s: (
                f"{s.slot_date.strftime('%d/%m/%Y')} "
                f"{s.start_time.strftime('%H:%M')}–{s.end_time.strftime('%H:%M')}"
            )

            tutor_profile = getattr(self.tutor, 'tutor_profile', None)
            if tutor_profile:
                self.fields['subject_ref'].queryset = tutor_profile.subjects_taught.all()
            else:
                self.fields['subject_ref'].queryset = (
                    self.fields['subject_ref'].queryset.none()
                )

        self.fields['subject_ref'].empty_label = '-- Selecciona una materia --'
        self.fields['subject_ref'].required = True

    class Meta:
        model = ClassSession
        fields = ['subject_ref', 'availability_slot', 'notes']
        widgets = {
            'subject_ref': forms.Select(attrs={'class': 'form-select'}),
            'notes': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 3,
                'placeholder': 'Describe los temas que quieres trabajar en la sesión',
            }),
        }
        labels = {
            'subject_ref': 'Materia',
            'notes': 'Notas / Contexto de la sesión',
        }
        error_messages = {
            'subject_ref': {'required': 'Por favor selecciona una materia.'},
            'notes': {'required': 'Por favor describe los temas que quieres trabajar.'},
        }

    def clean_slot_date(self):
        slot_date = self.cleaned_data.get('slot_date')
        if not slot_date:
            return slot_date
        today = timezone.localdate()
        if slot_date < today:
            raise forms.ValidationError(
                'La fecha debe ser hoy o posterior. '
                'No se pueden solicitar sesiones en fechas pasadas.'
            )
        return slot_date

    def clean_notes(self):
        notes = self.cleaned_data.get('notes', '').strip()
        if not notes:
            raise forms.ValidationError('Por favor describe los temas que quieres trabajar.')
        if len(notes) < 10:
            raise forms.ValidationError('La descripción debe tener al menos 10 caracteres.')
        return notes

    def clean(self):
        cleaned = super().clean()
        slot = cleaned.get('availability_slot')
        slot_date = cleaned.get('slot_date')

        if not slot or not slot_date:
            return cleaned

        if slot.slot_date != slot_date:
            self.add_error(
                'slot_date',
                'El horario seleccionado no corresponde a la fecha elegida.',
            )
            return cleaned

        if slot.is_booked:
            self.add_error(
                'availability_slot',
                'Este horario ya está reservado. Por favor elige otro.',
            )
            return cleaned

        now_time = timezone.localtime().time()
        today = timezone.localdate()
        if slot.slot_date == today and slot.start_time < now_time:
            self.add_error(
                'availability_slot',
                'Este horario ya ha caducado. Por favor elige otro.',
            )
            return cleaned

        duration = slot.duration_minutes
        duration = max(60, min(180, duration))

        ok, error_msg, _ = validate_session_against_availability(
            tutor=self.tutor,
            session_date=slot_date,
            session_time=slot.start_time,
            duration_minutes=duration,
        )
        if not ok:
            self.add_error(None, error_msg)

        cleaned['duration'] = duration
        cleaned['resolved_scheduled_date'] = slot_date
        cleaned['resolved_scheduled_time'] = slot.start_time
        return cleaned


def validate_material_file(file_obj, config, allowed_extensions):
    """
    Validate an uploaded material against the platform size limit and an
    extension whitelist ('.ext', lowercase). Returns a single error
    message string (first failing check wins), or None if the file is valid.
    """
    max_bytes = config.max_file_size_mb * 1024 * 1024
    if file_obj.size > max_bytes:
        return f'El archivo supera el límite de {config.max_file_size_mb}MB.'
    ext = os.path.splitext(file_obj.name)[1].lower()
    if ext not in allowed_extensions:
        permitted = ', '.join(e.lstrip('.') for e in allowed_extensions)
        return f'Tipo de archivo no permitido. Permitidos: {permitted}'
    return None


class SessionMaterialForm(forms.Form):
    material_file = forms.FileField(
        required=False,
        label='Archivo adjunto',
        widget=forms.ClearableFileInput(attrs={
            'class': 'form-control',
        }),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # help_text set here so it tracks the admin-configured size limit
        max_mb = PlatformConfig.get_config().max_file_size_mb
        self.fields['material_file'].help_text = (
            f'PDF, imagen o documento de Office (máx. {max_mb}MB)'
        )

    def clean(self):
        cleaned = super().clean()
        config = PlatformConfig.get_config()
        material_file = cleaned.get('material_file')
        if material_file:
            allowed = [f'.{ext.strip()}' for ext in config.allowed_file_types.split(',')]
            error = validate_material_file(material_file, config, allowed)
            if error:
                self.add_error('material_file', error)
        return cleaned


