from __future__ import annotations

import datetime
import logging

from django.utils import timezone

from apps.academicTutoring.models import AvailabilityBlock, AvailabilitySlot, ClassSession

logger = logging.getLogger(__name__)


def get_available_slots(tutor, from_date=None, include_booked=False):
    """
    Returns unbooked AvailabilitySlots for the tutor's active block.
    With include_booked=True, booked slots are kept too, so callers can
    compute day-level availability (fully-booked days) from the full set.
    Callers should annotate is_expired on each slot if they need to
    distinguish past-time slots from future ones.
    """
    today = from_date or timezone.localdate()
    active_block = AvailabilityBlock.objects.filter(
        tutor=tutor,
        end_date__gte=today,
        start_date__lte=today + datetime.timedelta(days=13),
    ).first()
    if not active_block or not active_block.is_published:
        return AvailabilitySlot.objects.none()
    slots = active_block.slots.filter(slot_date__gte=today)
    if not include_booked:
        slots = slots.filter(is_booked=False)
    return slots.order_by('slot_date', 'start_time')



def find_slot_for_session(tutor, session_date: datetime.date,
                          session_time: datetime.time):
    """
    Find an AvailabilitySlot matching (tutor, session_date, session_time).
    Returns AvailabilitySlot | None.
    """
    today = timezone.localdate()
    active_block = AvailabilityBlock.objects.filter(
        tutor=tutor,
        end_date__gte=today,
    ).first()
    if not active_block:
        return None
    return active_block.slots.filter(
        slot_date=session_date,
        start_time=session_time,
    ).first()


def validate_session_against_availability(
    tutor,
    session_date: datetime.date,
    session_time: datetime.time,
    duration_minutes: int,
) -> tuple[bool, str | None, object | None]:
    """
    Validates that an unbooked AvailabilitySlot exists for (tutor, date, time)
    and that no conflicting ClassSession exists.
    """
    slot = find_slot_for_session(tutor, session_date, session_time)

    if slot is None:
        return (
            False,
            f'El tutor no tiene disponibilidad el '
            f'{session_date.strftime("%d/%m/%Y")} a las '
            f'{session_time.strftime("%H:%M")}. '
            f'Por favor elige un horario dentro de la disponibilidad publicada.',
            None,
        )

    if slot.is_booked:
        return (
            False,
            f'El horario del {session_date.strftime("%d/%m/%Y")} a las '
            f'{session_time.strftime("%H:%M")} ya está reservado.',
            None,
        )

    conflict = ClassSession.objects.filter(
        tutor=tutor,
        scheduled_date=session_date,
        scheduled_time=session_time,
        status__in=['pending', 'confirmed'],
    ).exists()

    if conflict:
        return (
            False,
            f'El tutor ya tiene una sesión programada el '
            f'{session_date.strftime("%d/%m/%Y")} a las '
            f'{session_time.strftime("%H:%M")}. Por favor elige otro horario.',
            None,
        )

    return True, None, slot
