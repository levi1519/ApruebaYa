from django import template

register = template.Library()


@register.filter
def getitem(obj, key):
    """Permite acceder a dict/objeto con clave dinámica en templates."""
    try:
        return obj[key]
    except (KeyError, TypeError, IndexError):
        return ''


@register.filter
def get_options(question):
    """Retorna lista de tuplas (letra, texto) con las 4 opciones de la pregunta."""
    return [
        ('A', question.option_a or ''),
        ('B', question.option_b or ''),
        ('C', question.option_c or ''),
        ('D', question.option_d or ''),
    ]


@register.filter
def get_option_images(question):
    """Retorna dict {letra: image_field_or_None} para las 4 opciones."""
    return {
        'A': question.option_a_image if question.option_a_image else None,
        'B': question.option_b_image if question.option_b_image else None,
        'C': question.option_c_image if question.option_c_image else None,
        'D': question.option_d_image if question.option_d_image else None,
    }


@register.filter
def subtract(value, arg):
    """Resta: value - arg. Uso: {{ value|subtract:arg }}"""
    try:
        return int(value) - int(arg)
    except (ValueError, TypeError):
        return 0


@register.filter
def filter_by_type(materials, material_type):
    """Filtra una lista de SessionMaterial por material_type."""
    return [m for m in materials if getattr(m, 'material_type', None) == material_type]
