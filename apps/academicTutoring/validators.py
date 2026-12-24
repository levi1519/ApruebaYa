"""Validators for academicTutoring meeting links."""
from urllib.parse import urlparse

from django.core.exceptions import ValidationError

GOOGLE_MEET_DOMAIN = 'meet.google.com'


def validate_google_meet_url(url):
    """
    Ensure the given URL is a Google Meet link (meet.google.com).

    The platform supports Google Meet links only. Raises ValidationError
    (Spanish message) for any other domain. Returns the URL unchanged so
    it can be used directly in a clean_<field> method.
    """
    host = urlparse(url).netloc.lower().split(':')[0]
    if host != GOOGLE_MEET_DOMAIN:
        raise ValidationError('El enlace debe ser de Google Meet (meet.google.com).')
    return url
