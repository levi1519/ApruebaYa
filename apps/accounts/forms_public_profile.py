"""
Formulario para que el tutor edite los campos de su perfil público.
Archivo: apps/accounts/forms_public_profile.py

Se mantiene separado de forms.py para no alterar el módulo existente.
Importar desde views con:
    from apps.accounts.forms_public_profile import TutorPublicProfileForm
"""

from django import forms

from .models import TutorProfile


class TutorPublicProfileForm(forms.ModelForm):
    """
    Permite al tutor completar los campos visibles en su perfil público:
    headline, bio, education, teaching_style, languages, availability_note.

    Restricciones:
    - No toca datos de cuenta (email, contraseña, tarifa, documentos).
    - Todos los campos son opcionales para no bloquear el flujo inicial.
    - Las longitudes máximas reflejan los max_length del modelo.
    """

    headline = forms.CharField(
        required=False,
        max_length=120,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'Ej: Ing. en Sistemas · 4 años enseñando Django',
        }),
        label='Titular del perfil',
        help_text='Una línea breve que aparece debajo de tu nombre.',
    )

    bio = forms.CharField(
        required=False,
        max_length=600,
        widget=forms.Textarea(attrs={
            'class': 'form-control',
            'rows': 4,
            'placeholder': 'Cuéntale a los estudiantes quién eres, qué te apasiona, etc.',
        }),
        label='Sobre mí',
        help_text='Presentación libre. Máximo 600 caracteres.',
    )

    education = forms.CharField(
        required=False,
        max_length=400,
        widget=forms.Textarea(attrs={
            'class': 'form-control',
            'rows': 3,
            'placeholder': 'Ej: Ingeniero en Sistemas – ESPOL (2020)\nMáster en Data Science – UTPL (2023)',
        }),
        label='Formación académica',
        help_text='Títulos, instituciones y años. Puede usar saltos de línea.',
    )

    teaching_style = forms.CharField(
        required=False,
        max_length=350,
        widget=forms.Textarea(attrs={
            'class': 'form-control',
            'rows': 3,
            'placeholder': 'Ej: Empiezo con teoría breve, luego resolvemos ejercicios reales juntos.',
        }),
        label='Mi metodología',
        help_text='Describe cómo estructuras tus sesiones. Máximo 350 caracteres.',
    )

    languages = forms.CharField(
        required=False,
        max_length=120,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'Español, Inglés',
        }),
        label='Idiomas de clase',
        help_text='Idiomas en que puedes impartir tus tutorías.',
    )

    availability_note = forms.CharField(
        required=False,
        max_length=200,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'Ej: Disponible lunes a viernes de 18:00 a 21:00',
        }),
        label='Nota de disponibilidad',
        help_text='Texto libre sobre cuándo sueles estar disponible.',
    )
    
    experience = forms.CharField(
        required=False,
        max_length=600,
        widget=forms.Textarea(attrs={
            'class': 'form-control',
            'rows': 4,
            'placeholder': 'Ej: 5 años enseñando matemáticas universitarias, ex-docente ESPOL...',
        }),
        label='Experiencia',
        help_text='Tu trayectoria como tutor o docente. Máximo 600 caracteres.',
    )
    
    technical_skills = forms.CharField(
        required=False,
        max_length=500,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'Python, Django, PostgreSQL, SQL Server, React...',
        }),
        label='Habilidades técnicas',
        help_text='Tecnologías o herramientas separadas por coma.',
    )

    class Meta:
        model = TutorProfile
        fields = [
            'headline',
            'bio',
            'education',
            'experience',
            'teaching_style',
            'languages',
            'availability_note',
            'technical_skills',
        ]

    def clean_bio(self):
        bio = self.cleaned_data.get('bio', '').strip()
        if bio and len(bio) > 600:
            raise forms.ValidationError('La presentación no puede superar los 600 caracteres.')
        return bio

    def clean_teaching_style(self):
        style = self.cleaned_data.get('teaching_style', '').strip()
        if style and len(style) > 350:
            raise forms.ValidationError('La metodología no puede superar los 350 caracteres.')
        return style
    
    def clean_experience(self):
        exp = self.cleaned_data.get('experience', '').strip()
        if exp and len(exp) > 600:
            raise forms.ValidationError('La experiencia no puede superar los 600 caracteres.')
        return exp
    
    def clean_technical_skills(self):
        skills = self.cleaned_data.get('technical_skills', '').strip()
        if skills and len(skills) > 500:
            raise forms.ValidationError('Las habilidades técnicas no pueden superar los 500 caracteres.')
        return skills