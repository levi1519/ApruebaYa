from django import template

register = template.Library()

@register.filter
def selected_ids(value):
    """Convert form field value to a list of string IDs for checkbox comparison.

    Handles both raw POST data (list of strings) and cleaned data
    (list of model instances) returned by BoundField.value().
    """
    if value is None:
        return []
    ids = []
    for item in value:
        if isinstance(item, str):
            ids.append(item)
        else:
            ids.append(str(item.pk if hasattr(item, 'pk') else item))
    return ids
