from datetime import date, timedelta

from django import forms
from django.contrib.auth.forms import UserCreationForm, AuthenticationForm
from django.core.exceptions import ValidationError
from django.utils import timezone

from .ecuador_data import PROVINCE_CHOICES, PROVINCE_CITY_MAP
from .models import User, TutorProfile, ClientProfile, Subject
from .services import sanitize_filename
from apps.academicTutoring.models import AvailabilityBlock, PlatformConfig


def normalize_name(value):
    """Trim and title-case a person's full name for consistent storage."""
    return value.strip().title()


# Standard Django pattern for a multi-file upload field (FileField alone
# does not support multiple files): the widget allows selection of several
# files and clean() validates each one individually, returning a list.
class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleFileField(forms.FileField):
    def __init__(self, *args, **kwargs):
        kwargs.setdefault('widget', MultipleFileInput())
        super().__init__(*args, **kwargs)

    def clean(self, data, initial=None):
        single_clean = super().clean
        if isinstance(data, (list, tuple)):
            return [single_clean(d, initial) for d in data]
        return [single_clean(data, initial)] if data else []


# Flatten all known cities for the declared_city <select> (deduplicated)
_ALL_CITIES = set()
for _cities in PROVINCE_CITY_MAP.values():
    _ALL_CITIES.update(_cities)
ALL_CITY_CHOICES = [('', 'Selecciona una ciudad')] + sorted((c, c) for c in _ALL_CITIES) + [('Otra', 'Otra')]


def _save_profile_changes(profile, user, form, commit=True):
    """Persist shared profile edits: user email and avatar removal."""
    if user:
        user.email = form.cleaned_data['email']
        if commit:
            user.save()
    if form.cleaned_data.get('remove_avatar') and not form.cleaned_data.get('avatar'):
        profile.avatar = None
    if commit:
        profile.save()
    return profile


def _verify_password_on_email_change(form):
    """Require the current password before an email change is accepted.
    Shared by both profile-edit forms; a no-op when the email is unchanged."""
    user = form.user
    new_email = form.cleaned_data.get('email')
    if not (user and new_email and new_email != user.email):
        return
    password = form.cleaned_data.get('current_password')
    if not password:
        form.add_error('current_password', 'Ingresa tu contraseña actual para cambiar el correo electrónico.')
    elif not user.check_password(password):
        form.add_error('current_password', 'La contraseña actual es incorrecta.')


class _BaseRegistrationForm(UserCreationForm):
    """Shared base for tutor/student registration forms."""
    avatar = forms.ImageField(
        required=False,
        widget=forms.FileInput(attrs={
            'class': 'form-control',
            'accept': 'image/jpeg,image/png,image/webp'
        }),
        label='Foto de Perfil',
        help_text='Sube tu foto (JPG, PNG, máximo 5MB). Opcional.'
    )
    declared_province = forms.ChoiceField(
        choices=PROVINCE_CHOICES,
        required=True,
        widget=forms.Select(attrs={'class': 'form-control'}),
        label='Provincia',
    )
    declared_city = forms.CharField(
        required=True,
        widget=forms.Select(choices=ALL_CITY_CHOICES, attrs={'class': 'form-control'}),
        label='Ciudad',
    )
    declared_city_manual = forms.CharField(
        required=False,
        max_length=100,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'Ingresa el nombre de tu ciudad'
        }),
        label='Ciudad (ingreso manual)',
    )

    class Meta:
        model = User
        fields = ['name', 'email', 'password1', 'password2']
        widgets = {
            'name': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Nombre completo'
            }),
            'email': forms.EmailInput(attrs={
                'class': 'form-control',
                'placeholder': 'correo@ejemplo.com'
            }),
        }
        labels = {
            'name': 'Nombre y apellidos',
            'email': 'Correo Electrónico',
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['password1'].widget.attrs.update({
            'class': 'form-control',
            'placeholder': 'Contraseña'
        })
        self.fields['password1'].label = 'Contraseña'
        self.fields['password1'].help_text = (
            'Mínimo 8 caracteres, con letras mayúsculas y minúsculas, '
            'al menos 1 número y al menos 1 símbolo.'
        )

        self.fields['password2'].widget.attrs.update({
            'class': 'form-control',
            'placeholder': 'Confirmar contraseña'
        })
        self.fields['password2'].label = 'Confirmar Contraseña'
        self.fields['password2'].help_text = 'Ingresa la misma contraseña para verificación.'

        self.fields['name'].error_messages = {
            'required': 'Por favor ingresa tu nombre y apellidos.',
            'max_length': 'El nombre no puede tener más de 200 caracteres.',
        }
        self.fields['email'].error_messages = {
            'required': 'Por favor ingresa tu correo electrónico.',
            'invalid': 'Por favor ingresa un correo electrónico válido.',
            'unique': 'Este correo electrónico ya está registrado.',
        }
        if 'birth_date' in self.fields:
            self.fields['birth_date'].widget.attrs['max'] = date.today().isoformat()

    def clean_name(self):
        name = self.cleaned_data.get('name', '').strip()
        if len(name) < 10:
            raise forms.ValidationError('El nombre completo debe tener al menos 10 caracteres.')
        if ' ' not in name:
            raise forms.ValidationError('Ingresa tu nombre y apellido(s), separados por un espacio.')
        return normalize_name(name)

    def clean_cedula(self):
        cedula = self.cleaned_data.get('cedula', '').strip()
        if not cedula:
            raise forms.ValidationError('La cédula es obligatoria.')
        if not cedula.isdigit() or len(cedula) != 10:
            raise forms.ValidationError('La cédula debe tener 10 dígitos.')
        if not cedula.startswith('09'):
            raise forms.ValidationError('La cédula debe empezar con 09.')
        if self.profile_model.objects.filter(cedula=cedula).exists():
            raise forms.ValidationError('Esta cédula ya está registrada.')
        return cedula

    def clean_phone_number(self):
        # Format-only check: whether the phone is required stays governed by
        # each subclass field and the require_student_phone config flag.
        phone = (self.cleaned_data.get('phone_number') or '').strip()
        if phone:
            if not phone.isdigit() or len(phone) != 10:
                raise forms.ValidationError('El teléfono debe tener exactamente 10 dígitos.')
            if not phone.startswith('09'):
                raise forms.ValidationError('El teléfono debe empezar con 09.')
            if self.profile_model.objects.filter(phone_number=phone).exists():
                raise forms.ValidationError('Este número de teléfono ya está registrado.')
        return phone

    def clean_email(self):
        email = self.cleaned_data.get('email')
        if email and User.objects.filter(email=email).exists():
            raise ValidationError('Este correo electrónico ya está registrado.')
        return email

    def clean_password2(self):
        password1 = self.cleaned_data.get('password1')
        password2 = self.cleaned_data.get('password2')
        if password1 and password2 and password1 != password2:
            raise ValidationError('Las contraseñas no coinciden.')
        return password2

    def _validate_declared_city(self, cleaned_data):
        declared_city = cleaned_data.get('declared_city')
        declared_city_manual = cleaned_data.get('declared_city_manual', '').strip()
        if declared_city == 'Otra' and not declared_city_manual:
            self.add_error(
                'declared_city_manual',
                'Debes ingresar el nombre de la ciudad si seleccionas "Otra".'
            )


class TutorRegistrationForm(_BaseRegistrationForm):
    """Form for tutor registration"""
    # Profile model used by the base class for per-role duplicate checks
    profile_model = TutorProfile

    subjects_taught = forms.ModelMultipleChoiceField(
        queryset=Subject.objects.select_related('knowledge_area').order_by('knowledge_area__name', 'name'),
        required=False,
        widget=forms.CheckboxSelectMultiple(),
        label='Materias que enseñas',
        help_text='Selecciona hasta 5 materias'
    )
    bio = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={
            'class': 'form-control',
            'rows': 3,
            'placeholder': 'Cuéntanos sobre ti (opcional)'
        }),
        label='Biografía'
    )
    experience = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={
            'class': 'form-control',
            'rows': 3,
            'placeholder': 'Tu experiencia enseñando (opcional)'
        }),
        label='Experiencia'
    )
    cedula = forms.CharField(
        required=True,
        max_length=10,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'Ej: 0912345678',
            'maxlength': '10',
            'inputmode': 'numeric',
            'pattern': '09[0-9]{8}',
        }),
        label='Cédula / ID Nacional',
        help_text='10 dígitos, debe empezar con 09.',
    )
    university_name = forms.CharField(
        required=False,
        max_length=200,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'Ej: Universidad de Guayaquil, ESPOL, UCSG'
        }),
        label='Universidad / Institución donde enseñas',
        help_text='Si actualmente enseñas en una universidad o institución'
    )
    is_foreign_institution = forms.BooleanField(
        required=False,
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input',
                                            'id': 'id_is_foreign_institution'}),
        label='La institución es del extranjero'
    )
    university_url = forms.URLField(
        required=False,
        widget=forms.URLInput(attrs={
            'class': 'form-control',
            'placeholder': 'https://www.universidad.edu',
            'id': 'university_url_field'
        }),
        label='URL de la institución extranjera',
        help_text='Requerido si la institución es extranjera'
    )
    phone_number = forms.CharField(
        required=False,
        max_length=10,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': '0999999999',
            'maxlength': '10',
            'inputmode': 'numeric',
            'pattern': '09[0-9]{8}',
        }),
        label='Número de Teléfono',
        help_text='10 dígitos, debe empezar con 09. Número de contacto para uso administrativo de la plataforma.'
    )
    cv_file = forms.FileField(
        required=False,
        widget=forms.ClearableFileInput(attrs={'class': 'form-control', 'accept': '.pdf'}),
        label='Curriculum Vitae (PDF)',
        help_text='Sube tu CV en formato PDF. Maximo 5MB.'
    )
    employment_status = forms.ChoiceField(
        choices=[('', 'Selecciona tu situacion laboral')] + [
            ('desempleado', 'Desempleado / Freelancer'),
            ('empleado_no_docente', 'Empleado (no sector educativo)'),
            ('docente_activo', 'Docente activo en institucion'),
        ],
        required=True,
        widget=forms.Select(attrs={'class': 'form-control'}),
        label='Situacion laboral actual',
    )
    id_document_file = forms.FileField(
        required=False,
        widget=forms.ClearableFileInput(attrs={'class': 'form-control', 'accept': '.pdf,.jpg,.jpeg,.png'}),
        label='Cédula de identidad',
        help_text='PDF o imagen de tu cédula vigente'
    )
    education_level = forms.ChoiceField(
        choices=[('', 'Selecciona tu nivel educativo')] + [
            ('bachiller', 'Bachiller'),
            ('tecnico', 'Tecnico / Tecnologo'),
            ('universitario', 'Universitario / Egresado'),
            ('posgrado', 'Posgrado (Maestria / Doctorado)'),
        ],
        required=True,
        widget=forms.Select(attrs={'class': 'form-control'}),
        label='Nivel de educacion alcanzado',
    )
    education_certificate_file = forms.FileField(
        required=False,
        widget=forms.ClearableFileInput(attrs={'class': 'form-control', 'accept': '.pdf,.jpg,.jpeg,.png'}),
        label='Certificado de nivel educativo',
        help_text='Titulo, diploma o certificado que acredite el nivel declarado'
    )
    institution_id = forms.IntegerField(
        required=False,
        widget=forms.HiddenInput(),
        label='ID de institucion seleccionada'
    )
    institution_manual = forms.CharField(
        required=False,
        max_length=300,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'Nombre de la institucion si no aparece en la lista'
        }),
        label='Institucion (ingreso manual)',
    )
    institutional_credential_file = forms.FileField(
        required=False,
        widget=forms.ClearableFileInput(attrs={'class': 'form-control', 'accept': '.pdf,.jpg,.jpeg,.png'}),
        label='Credencial institucional',
        help_text='Carnet o ID de la institucion donde eres docente activo'
    )
    knowledge_document_file = MultipleFileField(
        required=False,
        widget=MultipleFileInput(attrs={'accept': '.pdf', 'style': 'display:none;', 'onchange': 'handleFiles(this.files)'}),
        label='Justificacion de conocimientos (PDF, hasta 5 archivos)',
        help_text='Documentos que justifiquen tu dominio del area (tesis, certificado, portafolio, etc.). Se combinan en un solo PDF.'
    )
    birth_date = forms.DateField(
        required=True,
        widget=forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
        label='Fecha de nacimiento',
        help_text='Debes ser mayor de 18 anos para registrarte como tutor.',
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['subjects_taught'].error_messages = {
            'required': 'Por favor ingresa las materias que enseñas.',
            'max_length': 'La descripción de materias es demasiado larga.',
        }

    def clean_subjects_taught(self):
        subjects = self.cleaned_data.get('subjects_taught')
        if not subjects or subjects.count() == 0:
            raise ValidationError('Debes seleccionar al menos una materia.')
        max_subjects = PlatformConfig.get_config().max_subjects_per_tutor
        if subjects.count() > max_subjects:
            raise ValidationError(
                f'Solo puedes seleccionar un maximo de {max_subjects} materias.'
            )
        return subjects

    def clean(self):
        cleaned_data = super().clean()
        config = PlatformConfig.get_config()

        cv_file = cleaned_data.get('cv_file')
        if config.require_tutor_cv and not cv_file:
            self.add_error('cv_file', 'El CV en PDF es obligatorio para registrarte como tutor.')

        if cv_file:
            max_bytes = config.max_file_size_mb * 1024 * 1024
            if cv_file.size > max_bytes:
                self.add_error('cv_file', f'El archivo supera el limite de {config.max_file_size_mb}MB.')
            if not cv_file.name.lower().endswith('.pdf'):
                self.add_error('cv_file', 'El CV debe estar en formato PDF.')

        employment_status = cleaned_data.get('employment_status')
        institutional_file = cleaned_data.get('institutional_credential_file')
        if employment_status == 'docente_activo':
            institution_id = cleaned_data.get('institution_id')
            institution_manual = cleaned_data.get('institution_manual', '').strip()
            if not institution_id and not institution_manual:
                self.add_error(
                    'institution_manual',
                    'Debes especificar tu institución si eres docente activo.'
                )
            if config.require_tutor_institutional_credential and not institutional_file:
                self.add_error(
                    'institutional_credential_file',
                    'Debes subir tu carnet o ID institucional si eres docente activo.'
                )

        education_cert = cleaned_data.get('education_certificate_file')
        if config.require_tutor_education_certificate and not education_cert:
            self.add_error(
                'education_certificate_file',
                'Debes subir el certificado de tu nivel educativo.'
            )

        knowledge_docs = cleaned_data.get('knowledge_document_file') or []
        if config.require_tutor_knowledge_document and not knowledge_docs:
            self.add_error('knowledge_document_file', 'Este documento es requerido segun la configuracion de la plataforma.')
        if len(knowledge_docs) > 5:
            self.add_error('knowledge_document_file', 'Puedes subir maximo 5 archivos PDF.')
        max_mb = config.max_file_size_mb
        for knowledge_doc in knowledge_docs:
            if knowledge_doc.size > max_mb * 1024 * 1024:
                self.add_error('knowledge_document_file', f'Cada archivo no debe superar {max_mb}MB.')
            if not knowledge_doc.name.lower().endswith('.pdf'):
                self.add_error('knowledge_document_file', 'Solo se aceptan archivos PDF.')

        avatar = cleaned_data.get('avatar')
        if config.require_tutor_photo and not avatar:
            self.add_error('avatar', 'La foto de perfil es obligatoria.')

        id_doc = cleaned_data.get('id_document_file')
        if config.require_tutor_id_document and not id_doc:
            self.add_error(
                'id_document_file',
                'Debes subir tu cédula de identidad.'
            )

        self._validate_declared_city(cleaned_data)

        return cleaned_data

    def clean_birth_date(self):
        birth_date = self.cleaned_data.get('birth_date')
        if birth_date:
            today = date.today()
            if birth_date > today:
                raise forms.ValidationError('La fecha de nacimiento no puede ser una fecha futura.')
            age = today.year - birth_date.year - (
                (today.month, today.day) < (birth_date.month, birth_date.day)
            )
            min_age = PlatformConfig.get_config().min_tutor_age
            if age < min_age:
                raise forms.ValidationError(
                    f'Debes tener al menos {min_age} anos para registrarte como tutor.'
                )
        return birth_date

    def save(self, commit=True, country_code=''):
        user = super().save(commit=False)
        user.user_type = 'tutor'
        user.username = self.cleaned_data['email']
        user.country_code = country_code
        if commit:
            user.save()
            profile = TutorProfile.objects.create(
                user=user,
                bio=self.cleaned_data.get('bio', ''),
                experience=self.cleaned_data.get('experience', ''),
                phone_number=self.cleaned_data.get('phone_number', '')
            )
            profile.cedula = self.cleaned_data.get('cedula', '')
            if self.cleaned_data.get('avatar'):
                profile.avatar = self.cleaned_data.get('avatar')
            profile.university_name = self.cleaned_data.get('university_name', '')
            profile.university_url = self.cleaned_data.get('university_url', '')
            profile.is_foreign_institution = self.cleaned_data.get('is_foreign_institution', False)
            if self.cleaned_data.get('cv_file'):
                profile.cv_file = self.cleaned_data['cv_file']
            if self.cleaned_data.get('institutional_credential_file'):
                profile.institutional_credential_file = self.cleaned_data['institutional_credential_file']
            if self.cleaned_data.get('id_document_file'):
                _id_doc = self.cleaned_data["id_document_file"]
                _id_doc.name = sanitize_filename(_id_doc.name)
                profile.id_document_file = _id_doc
            profile.save()
            subjects = self.cleaned_data.get('subjects_taught')
            if subjects:
                profile.subjects_taught.set(subjects)
        return user


class ClientRegistrationForm(_BaseRegistrationForm):
    """Form for client/student registration"""
    # Profile model used by the base class for per-role duplicate checks
    profile_model = ClientProfile

    cedula = forms.CharField(
        required=True,
        max_length=10,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'Ej: 0912345678',
            'maxlength': '10',
            'inputmode': 'numeric',
            'pattern': '09[0-9]{8}',
        }),
        label='Cédula / Identificación',
        help_text='10 dígitos, debe empezar con 09.',
    )
    university_name = forms.CharField(
        required=False,
        max_length=200,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'Ej: Universidad de Guayaquil, ESPOL'
        }),
        label='Universidad donde estudias',
        help_text='Requerido solo si eres estudiante universitario'
    )
    student_type = forms.ChoiceField(
        choices=[('', 'Selecciona tu tipo de estudiante')] + [
            ('universitario', 'Estudiante universitario'),
            ('autodidacta', 'Autodidacta / Aprendiz independiente'),
        ],
        required=True,
        widget=forms.Select(attrs={'class': 'form-control'}),
        label='Como describirias tu perfil de aprendizaje?',
    )
    id_document_file = forms.FileField(
        required=False,
        widget=forms.ClearableFileInput(attrs={'class': 'form-control', 'accept': '.pdf,.jpg,.jpeg,.png'}),
        label='Cedula de identidad',
        help_text='PDF o imagen de tu cedula vigente'
    )
    enrollment_file = forms.FileField(
        required=False,
        widget=forms.ClearableFileInput(attrs={'class': 'form-control', 'accept': '.pdf,.jpg,.jpeg,.png'}),
        label='Carnet o constancia de matricula',
        help_text='Carnet estudiantil vigente o constancia de matricula'
    )
    institution_id = forms.IntegerField(
        required=False,
        widget=forms.HiddenInput(),
    )
    institution_manual = forms.CharField(
        required=False,
        max_length=300,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'Nombre de tu institucion si no aparece en la lista'
        }),
        label='Institucion (ingreso manual)',
    )
    birth_date = forms.DateField(
        required=True,
        widget=forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
        label='Fecha de nacimiento',
        help_text='Requerida para verificar si eres menor de edad.',
    )
    phone_number = forms.CharField(
        required=False,
        max_length=10,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': '0999999999',
            'maxlength': '10',
            'inputmode': 'numeric',
            'pattern': '09[0-9]{8}',
        }),
        label='Número de Teléfono Celular',
        help_text='10 dígitos, debe empezar con 09. Número de contacto para emergencias.'
    )

    def clean_birth_date(self):
        birth_date = self.cleaned_data.get('birth_date')
        if birth_date:
            today = date.today()
            if birth_date > today:
                raise forms.ValidationError('La fecha de nacimiento no puede ser una fecha futura.')
            age = today.year - birth_date.year - (
                (today.month, today.day) < (birth_date.month, birth_date.day)
            )
            config = PlatformConfig.get_config()
            min_age = config.min_student_age
            if age < min_age:
                raise forms.ValidationError(
                    f'Debes tener al menos {min_age} anos para registrarte como estudiante.'
                )
        return birth_date

    def clean(self):
        cleaned_data = super().clean()
        config = PlatformConfig.get_config()

        if config.require_student_phone and not cleaned_data.get('phone_number'):
            self.add_error('phone_number', 'Debes ingresar tu número de teléfono.')

        id_doc = cleaned_data.get('id_document_file')
        if config.require_student_id_document and not id_doc:
            self.add_error(
                'id_document_file',
                'Debes subir tu cedula de identidad.'
            )

        student_type = cleaned_data.get('student_type')
        enrollment = cleaned_data.get('enrollment_file')
        if student_type == 'universitario' and config.require_student_document and not enrollment:
            self.add_error(
                'enrollment_file',
                'Debes subir tu carnet o documento institucional.'
            )

        if student_type == 'universitario':
            institution_id = cleaned_data.get('institution_id')
            institution_manual = cleaned_data.get('institution_manual', '').strip()
            if not institution_id and not institution_manual:
                self.add_error(
                    'institution_manual',
                    'Debes seleccionar o ingresar tu institución educativa.'
                )

        avatar = cleaned_data.get('avatar')
        if config.require_student_photo and not avatar:
            self.add_error('avatar', 'La foto de perfil es obligatoria.')

        self._validate_declared_city(cleaned_data)

        return cleaned_data

    def save(self, commit=True, country_code=''):
        user = super().save(commit=False)
        user.user_type = 'client'
        user.username = self.cleaned_data['email']
        user.country_code = country_code
        if commit:
            user.save()
            profile = ClientProfile.objects.create(user=user)
            profile.cedula = self.cleaned_data.get('cedula', '')
            if self.cleaned_data.get('avatar'):
                profile.avatar = self.cleaned_data.get('avatar')
            profile.university_name = self.cleaned_data.get('university_name', '')
            profile.phone_number = self.cleaned_data.get('phone_number', '')
            if self.cleaned_data.get('id_document_file'):
                _id_doc = self.cleaned_data["id_document_file"]
                _id_doc.name = sanitize_filename(_id_doc.name)
                profile.id_document_file = _id_doc
            profile.save()
        return user


class LoginForm(AuthenticationForm):
    """Custom login form"""
    username = forms.EmailField(
        widget=forms.EmailInput(attrs={
            'class': 'form-control',
            'placeholder': 'correo@ejemplo.com'
        }),
        label='Correo Electrónico',
        error_messages={
            'required': 'Por favor ingresa tu correo electrónico.',
            'invalid': 'Por favor ingresa un correo electrónico válido.',
        }
    )
    password = forms.CharField(
        widget=forms.PasswordInput(attrs={
            'class': 'form-control',
            'placeholder': 'Contraseña'
        }),
        label='Contraseña',
        error_messages={
            'required': 'Por favor ingresa tu contraseña.',
        }
    )

    error_messages = {
        'invalid_login': 'Por favor ingresa un correo electrónico y contraseña correctos. '
                        'Ten en cuenta que ambos campos pueden ser sensibles a mayúsculas.',
        'inactive': 'Esta cuenta está inactiva.',
    }


class TutorSubjectsForm(forms.ModelForm):
    """
    Formulario para que los tutores gestionen las materias que enseñan.
    Permite selección múltiple de materias existentes.
    """
    subjects_taught = forms.ModelMultipleChoiceField(
        queryset=Subject.objects.select_related('knowledge_area').order_by('knowledge_area__name', 'name'),
        required=False,
        widget=forms.CheckboxSelectMultiple(),
        label='Materias que enseño',
        help_text='Selecciona todas las materias que puedes enseñar (mantén Ctrl/Cmd para selección múltiple)'
    )

    class Meta:
        model = TutorProfile
        fields = ['subjects_taught']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['subjects_taught'].error_messages = {
            'required': 'Por favor selecciona al menos una materia.',
        }

    def clean_subjects_taught(self):
        subjects = self.cleaned_data.get('subjects_taught')
        if subjects and subjects.count() > 5:
            raise forms.ValidationError(
                'Solo puedes seleccionar un máximo de 5 materias. '
                'Has seleccionado %(count)d.',
                code='too_many',
                params={'count': subjects.count()}
            )
        return subjects


class ClientProfileEditForm(forms.ModelForm):
    """
    Formulario para editar el perfil del cliente/estudiante.
    Incluye campos del User (email) y ClientProfile (phone_number, bio).
    """
    email = forms.EmailField(
        required=True,
        widget=forms.EmailInput(attrs={
            'class': 'form-control',
            'placeholder': 'correo@ejemplo.com'
        }),
        label='Correo Electrónico',
        help_text='Tu correo para notificaciones y comunicación'
    )
    current_password = forms.CharField(
        required=False,
        widget=forms.PasswordInput(attrs={
            'class': 'form-control',
            'autocomplete': 'current-password'
        }),
        label='Contraseña actual',
        help_text='Requerida solo si cambias tu correo electrónico'
    )
    phone_number = forms.CharField(
        required=True,
        max_length=10,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': '0999999999'
        }),
        label='Número de Teléfono',
        help_text='Número de contacto para emergencias'
    )
    bio = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={
            'class': 'form-control',
            'rows': 4,
            'placeholder': 'Cuéntanos un poco sobre ti, tus intereses académicos, etc.'
        }),
        label='Biografía',
        help_text='Información adicional sobre ti (opcional)'
    )
    cedula = forms.CharField(
        required=False,
        max_length=10,
        widget=forms.TextInput(attrs={'class': 'form-control'}),
        label='Cédula / Identificación',
        help_text='Este dato solo puede ser modificado por un administrador.',
        disabled=True,
    )
    birth_date = forms.DateField(
        required=False,
        widget=forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
        label='Fecha de nacimiento',
    )
    avatar = forms.ImageField(
        required=False,
        widget=forms.FileInput(attrs={
            'class': 'form-control',
            'accept': 'image/jpeg,image/png,image/webp'
        }),
        label='Foto de Perfil',
        help_text='Sube tu foto (JPG, PNG, máximo 5MB). Opcional.'
    )
    document_file = forms.FileField(
        required=False,
        widget=forms.ClearableFileInput(attrs={'class': 'form-control'}),
        label='Documento',
        help_text='Actualiza tu documento de verificación (opcional)'
    )
    remove_avatar = forms.BooleanField(
        required=False,
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        label='Eliminar foto actual',
        help_text='Marca para eliminar tu foto de perfil actual'
    )

    class Meta:
        model = ClientProfile
        fields = ['phone_number', 'bio', 'cedula', 'birth_date', 'avatar', 'university_name', 'document_file']

    def __init__(self, *args, **kwargs):
        self.user = kwargs.pop('user', None)
        super().__init__(*args, **kwargs)
        if self.user:
            self.fields['email'].initial = self.user.email

    def clean_email(self):
        email = self.cleaned_data.get('email')
        if User.objects.filter(email=email).exclude(id=self.user.id).exists():
            raise ValidationError('Este correo electrónico ya está registrado.')
        return email

    def clean(self):
        cleaned_data = super().clean()
        config = PlatformConfig.get_config()
        if config.require_student_photo and not self.instance.avatar and not cleaned_data.get('avatar'):
            self.add_error('avatar', 'La foto de perfil es obligatoria.')
        if cleaned_data.get('remove_avatar') and config.require_student_photo:
            self.add_error('remove_avatar', 'No puedes eliminar la foto porque es obligatoria según la configuración de la plataforma.')
        _verify_password_on_email_change(self)
        return cleaned_data

    def save(self, commit=True):
        profile = super().save(commit=False)
        return _save_profile_changes(profile, self.user, self, commit=commit)


class _KeepCurrentRateField(forms.DecimalField):
    """Blank submissions count as 'no change' so the stored rate is never
    cleared and the cooldown timestamp is not reset by an empty field."""
    def has_changed(self, initial, data):
        if data in self.empty_values:
            return False
        return super().has_changed(initial, data)


class TutorProfileEditForm(forms.ModelForm):
    """
    Formulario para editar el perfil del tutor.
    Incluye campos del User (email) y TutorProfile (phone_number, bio, experience, hourly_rate).
    """
    email = forms.EmailField(
        required=True,
        widget=forms.EmailInput(attrs={
            'class': 'form-control',
            'placeholder': 'correo@ejemplo.com'
        }),
        label='Correo Electrónico',
        help_text='Tu correo para notificaciones y comunicación'
    )
    current_password = forms.CharField(
        required=False,
        widget=forms.PasswordInput(attrs={
            'class': 'form-control',
            'autocomplete': 'current-password'
        }),
        label='Contraseña actual',
        help_text='Requerida solo si cambias tu correo electrónico'
    )
    phone_number = forms.CharField(
        required=True,
        max_length=10,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': '0999999999'
        }),
        label='Número de Teléfono',
        help_text='Número de contacto para estudiantes'
    )
    bio = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={
            'class': 'form-control',
            'rows': 4,
            'placeholder': 'Cuéntanos sobre tu experiencia, metodología de enseñanza, etc.'
        }),
        label='Biografía',
        help_text='Información sobre ti que verán los estudiantes'
    )
    experience = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={
            'class': 'form-control',
            'rows': 3,
            'placeholder': 'Ej: 5 años enseñando matemáticas a nivel universitario...'
        }),
        label='Experiencia Profesional',
        help_text='Tu experiencia como tutor o docente (opcional)'
    )
    hourly_rate = _KeepCurrentRateField(
        required=False,
        max_digits=6,
        decimal_places=2,
        widget=forms.NumberInput(attrs={
            'class': 'form-control',
            'placeholder': '15.00',
            'step': '0.50'
        }),
        label='Tarifa por Hora (USD)',
        help_text='Precio por hora de tutoría (opcional)'
    )
    linkedin_url = forms.URLField(
        required=False,
        widget=forms.URLInput(attrs={
            'class': 'form-control',
            'placeholder': 'https://linkedin.com/in/tu-nombre'
        }),
        label='LinkedIn',
        help_text='Opcional — visible en tu perfil público'
    )
    cedula = forms.CharField(
        required=False,
        max_length=10,
        widget=forms.TextInput(attrs={'class': 'form-control'}),
        label='Cédula / Identificación',
        help_text='Este dato solo puede ser modificado por un administrador.',
        disabled=True,
    )
    birth_date = forms.DateField(
        required=False,
        widget=forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
        label='Fecha de nacimiento',
    )
    avatar = forms.ImageField(
        required=False,
        widget=forms.FileInput(attrs={'class': 'form-control', 'accept': 'image/*'}),
        label='Foto de Perfil',
        help_text='Sube una foto (JPG, PNG, máximo 5MB)'
    )
    document_file = forms.FileField(
        required=False,
        widget=forms.ClearableFileInput(attrs={'class': 'form-control'}),
        label='Documento',
        help_text='Actualiza tu documento de verificación (opcional)'
    )
    remove_avatar = forms.BooleanField(
        required=False,
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        label='Eliminar foto actual',
        help_text='Marca para eliminar tu foto de perfil actual'
    )

    class Meta:
        model = TutorProfile
        fields = ['phone_number', 'bio', 'experience', 'hourly_rate', 'linkedin_url', 'cedula', 'birth_date', 'avatar', 'university_name', 'document_file']

    def __init__(self, *args, **kwargs):
        self.user = kwargs.pop('user', None)
        super().__init__(*args, **kwargs)
        if self.user:
            self.fields['email'].initial = self.user.email
        # readonly (not disabled) so the current value still posts back; a
        # disabled input would arrive empty and blank out the stored rate.
        if self.instance and self.instance.pk and self.instance.hourly_rate_locked:
            self.fields['hourly_rate'].widget.attrs['readonly'] = True

    def clean_email(self):
        email = self.cleaned_data.get('email')
        if User.objects.filter(email=email).exclude(id=self.user.id).exists():
            raise ValidationError('Este correo electrónico ya está registrado.')
        return email

    def clean_hourly_rate(self):
        rate = self.cleaned_data.get('hourly_rate')
        config = PlatformConfig.get_config()

        if rate is None:
            # Blank submission keeps the stored rate instead of clearing it.
            if self.instance and self.instance.pk and self.instance.hourly_rate is not None:
                return self.instance.hourly_rate
            return rate

        # Rate unchanged: skip all rate-specific validation (min/max and
        # cooldown) so editing an unrelated field is never blocked by it.
        # Both operands are Decimal, so equality is exact — no float casting.
        if self.instance and self.instance.pk and rate == self.instance.hourly_rate:
            return rate

        min_rate = float(config.hourly_rate_min)
        if rate < min_rate:
            raise forms.ValidationError(
                f'La tarifa mínima permitida es ${min_rate:.2f}/hora.'
            )
        max_rate = float(config.hourly_rate_max)
        if rate > max_rate:
            raise forms.ValidationError(
                f'La tarifa máxima permitida es ${max_rate:.2f}/hora.'
            )

        if self.instance and self.instance.pk:
            profile = self.instance
            if profile.hourly_rate_updated_at:
                cooldown_days = config.hourly_rate_cooldown_days
                cooldown_until = (
                    profile.hourly_rate_updated_at +
                    timedelta(days=cooldown_days)
                )
                if timezone.now() < cooldown_until:
                    days_remaining = (
                        cooldown_until - timezone.now()
                    ).days + 1
                    raise forms.ValidationError(
                        f'No puedes modificar tu tarifa por '
                        f'{days_remaining} día(s) más. '
                        f'Disponible el '
                        f'{cooldown_until.strftime("%d/%m/%Y")}.'
                    )

        return rate

    def clean(self):
        cleaned_data = super().clean()
        config = PlatformConfig.get_config()
        existing_avatar = getattr(self.instance, 'avatar', None)
        if config.require_tutor_photo and not existing_avatar and not cleaned_data.get('avatar'):
            self.add_error('avatar', 'La foto de perfil es obligatoria.')
        if cleaned_data.get('remove_avatar') and config.require_tutor_photo:
            self.add_error('remove_avatar', 'No puedes eliminar la foto porque es obligatoria según la configuración de la plataforma.')
        _verify_password_on_email_change(self)
        return cleaned_data

    def save(self, commit=True):
        profile = super().save(commit=False)
        return _save_profile_changes(profile, self.user, self, commit=commit)


class TutorPayoutAccountForm(forms.ModelForm):
    """
    Form for registering/changing the tutor's simulated payout bank account.
    All fields required on first registration; leaving the account number
    blank on edit deletes the account, allowed only while the tutor has no
    active availability block.
    """
    payout_account_number = forms.CharField(
        required=False,
        max_length=20,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'Número de cuenta',
            'maxlength': '20',
            'autocomplete': 'off',
        }),
        label='Número de cuenta bancaria',
        help_text='Cuenta simulada para recibir comisiones. Solo se almacenan los últimos 4 dígitos.'
    )
    payout_account_holder_name = forms.CharField(
        required=True,
        max_length=150,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'Nombre del titular de la cuenta',
            'autocomplete': 'off',
        }),
        label='Titular de la cuenta',
    )
    payout_account_bank_name = forms.CharField(
        required=True,
        max_length=200,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'Ej: Banco Pichincha, Banco Guayaquil',
            'autocomplete': 'off',
        }),
        label='Nombre del banco',
    )
    payout_account_type = forms.ChoiceField(
        required=True,
        choices=[('', 'Selecciona tipo de cuenta'), ('ahorros', 'Ahorros'), ('corriente', 'Corriente')],
        widget=forms.Select(attrs={'class': 'form-select'}),
        label='Tipo de Cuenta',
    )

    class Meta:
        model = TutorProfile
        fields = ['payout_account_number', 'payout_account_type', 'payout_account_holder_name', 'payout_account_bank_name']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['payout_account_number'].initial = ''
        if self.instance and self.instance.pk and self.instance.payout_account_number:
            self.fields['payout_account_number'].required = False
            self.fields['payout_account_number'].help_text = 'Déjalo en blanco para eliminar la cuenta registrada (solo posible sin un bloque de disponibilidad activo).'
        if self.instance and self.instance.pk and self.instance.payout_account_type:
            self.fields['payout_account_type'].initial = self.instance.payout_account_type
        if self.instance and self.instance.pk and self.instance.payout_account_holder_name:
            self.fields['payout_account_holder_name'].initial = self.instance.payout_account_holder_name
        if self.instance and self.instance.pk and self.instance.payout_account_bank_name:
            self.fields['payout_account_bank_name'].initial = self.instance.payout_account_bank_name

    def clean_payout_account_number(self):
        value = self.cleaned_data.get('payout_account_number', '')
        if not value:
            return value
        digits_only = ''.join(c for c in value if c.isdigit())
        if len(digits_only) < 6 or len(digits_only) > 20:
            raise forms.ValidationError(
                'El número de cuenta debe tener entre 6 y 20 dígitos.'
            )
        return digits_only

    def clean(self):
        cleaned_data = super().clean()
        account_number = cleaned_data.get('payout_account_number', '')
        has_existing_account = bool(self.instance and self.instance.pk and self.instance.payout_account_number)
        if not account_number:
            if not has_existing_account:
                self.add_error(
                    'payout_account_number',
                    'Debes ingresar un número de cuenta bancaria.'
                )
            elif self._tutor_has_active_block():
                self.add_error(
                    'payout_account_number',
                    'No puedes eliminar tu cuenta de cobro mientras tengas un bloque de disponibilidad activo.'
                )
        return cleaned_data

    def _tutor_has_active_block(self):
        return AvailabilityBlock.objects.filter(tutor=self.instance.user, end_date__gte=timezone.localdate()).exists()

    def save(self, commit=True):
        profile = super().save(commit=False)
        account_number = self.cleaned_data.get('payout_account_number', '')
        if account_number:
            profile.payout_account_number = account_number
        else:
            profile.payout_account_number = None
            profile.payout_account_last_four = None
        if commit:
            profile.save()
        return profile
