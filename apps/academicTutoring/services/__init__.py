"""
Service functions for academicTutoring app.
Handles business logic for session management and tutoring operations.
"""

from django.db import transaction


@transaction.atomic
def start_meeting(session, user):
    """
    Start a meeting session.
    Returns: (success: bool, session: ClassSession|None, error: str|None)
    """
    try:
        if session.tutor != user:
            return False, None, 'Solo el tutor puede iniciar la reunión.'
        session.meeting_started = True
        session.save()
        return True, session, None
    except Exception as e:
        return False, None, str(e)


from .availability_service import (
    validate_session_against_availability,
)

__all__ = [
    'start_meeting',
    'validate_session_against_availability',
]