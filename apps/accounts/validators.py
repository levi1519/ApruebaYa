import re
from django.core.exceptions import ValidationError


class ComplexPasswordValidator:
    """
    Exige que la contraseña combine mayúsculas, minúsculas, al menos
    un número y al menos un símbolo, además de la longitud mínima que
    ya controla MinimumLengthValidator.
    """

    SYMBOL_PATTERN = re.compile(r'[^A-Za-z0-9]')

    def validate(self, password, user=None):
        errors = []
        if not re.search(r'[a-z]', password):
            errors.append('al menos una letra minúscula')
        if not re.search(r'[A-Z]', password):
            errors.append('al menos una letra mayúscula')
        if not re.search(r'[0-9]', password):
            errors.append('al menos un número')
        if not self.SYMBOL_PATTERN.search(password):
            errors.append('al menos un símbolo (ej: !@#$%*)')

        if errors:
            raise ValidationError(
                'La contraseña debe contener ' + ', '.join(errors) + '.',
                code='password_missing_complexity',
            )

    def get_help_text(self):
        return (
            'Tu contraseña debe contener letras mayúsculas y minúsculas, '
            'al menos un número y al menos un símbolo.'
        )
