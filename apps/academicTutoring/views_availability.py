from datetime import datetime, timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.utils import timezone
from django.views import View
from django.views.generic import TemplateView

from apps.accounts.mixins.roles import TutorRequiredMixin
from apps.accounts.models import User, TutorProfile
from .models import AvailabilityBlock, AvailabilitySlot
from .services.availability_service import get_available_slots


def _get_active_block(tutor, today=None):
    """Return the tutor's current active AvailabilityBlock, or None."""
    if today is None:
        today = timezone.localdate()
    return AvailabilityBlock.objects.filter(
        tutor=tutor,
        end_date__gte=today,
    ).first()


class TutorAvailabilityListView(TutorRequiredMixin, TemplateView):
    """Show current active block + its slots in a 14-day calendar grid."""
    template_name = 'core/tutor_availability.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        today = timezone.localdate()
        active_block = _get_active_block(self.request.user, today)
        context['active_block'] = active_block
        context['today'] = today
        if active_block:
            slots = active_block.slots.all().order_by('slot_date', 'start_time')
            context['slots'] = slots
            all_days = []
            offset = active_block.start_date.weekday()
            for _ in range(offset):
                all_days.append(None)
            for i in range(14):
                day = active_block.start_date + timedelta(days=i)
                day_slots = [s for s in slots if s.slot_date == day]
                all_days.append({
                    'date': day,
                    'slots': day_slots,
                })
            while len(all_days) % 7 != 0:
                all_days.append(None)
            weeks = [all_days[i:i+7] for i in range(0, len(all_days), 7)]
            context['weeks'] = weeks
        return context


class TutorAvailabilityCreateBlockView(TutorRequiredMixin, View):
    """Create a new AvailabilityBlock starting today."""
    def post(self, request):
        profile, _ = TutorProfile.objects.get_or_create_for_user(request.user)
        if not profile.has_payout_account:
            messages.error(
                request,
                'Debes registrar una cuenta bancaria de cobro antes de crear tu bloque de disponibilidad.'
            )
            return redirect('tutor_payout_settings')
        today = timezone.localdate()
        try:
            end_date = today + timedelta(days=13)
            block = AvailabilityBlock(tutor=request.user, start_date=today, end_date=end_date)
            block.full_clean()
            block.save()
            messages.success(
                request,
                f'Bloque de disponibilidad creado: {block.start_date} → {block.end_date}. '
                f'Agrega al menos 3 slots para publicarlo.'
            )
        except ValidationError as e:
            for field, errors in e.message_dict.items():
                for error in errors:
                    messages.error(request, error)
        return redirect('tutor_availability')

    def get(self, request):
        return redirect('tutor_availability')


class TutorAvailabilityAddSlotView(TutorRequiredMixin, View):
    """Add a new AvailabilitySlot to the active block."""
    def post(self, request):
        active_block = _get_active_block(request.user)
        if not active_block:
            messages.error(request, 'No tienes un bloque de disponibilidad activo.')
            return redirect('tutor_availability')

        slot_date_str = request.POST.get('slot_date', '').strip()
        start_time_str = request.POST.get('start_time', '').strip()

        if not slot_date_str or not start_time_str:
            messages.error(request, 'Debes indicar la fecha y la hora de inicio.')
            return redirect('tutor_availability')

        try:
            slot_date = datetime.strptime(slot_date_str, '%Y-%m-%d').date()
            start_time = datetime.strptime(start_time_str, '%H:%M').time()
        except ValueError:
            messages.error(request, 'Fecha u hora inválidas.')
            return redirect('tutor_availability')

        dt_start = datetime.combine(slot_date, start_time)
        end_time = (dt_start + timedelta(hours=2)).time()
        crosses_midnight = end_time <= start_time

        slot = AvailabilitySlot(
            block=active_block,
            slot_date=slot_date,
            start_time=start_time,
            end_time=end_time,
            crosses_midnight=crosses_midnight,
        )
        try:
            slot.full_clean()
            slot.save()
            count = active_block.slot_count
            if count >= 3:
                messages.success(
                    request,
                    f'Slot agregado: {slot_date.strftime("%d/%m/%Y")} '
                    f'{start_time.strftime("%H:%M")}–{slot.end_time.strftime("%H:%M")}. '
                    f'Tu disponibilidad ya está publicada ({count} slots).'
                )
            else:
                messages.success(
                    request,
                    f'Slot agregado. Te faltan {3 - count} slot(s) más para publicar tu disponibilidad.'
                )
        except ValidationError as e:
            for field, errors in e.message_dict.items():
                for error in errors:
                    messages.error(request, error)

        return redirect('tutor_availability')

    def get(self, request):
        return redirect('tutor_availability')


class TutorAvailabilityDeleteSlotView(TutorRequiredMixin, View):
    """Delete a slot only if it is NOT booked."""
    def post(self, request, pk):
        slot = get_object_or_404(AvailabilitySlot, pk=pk, block__tutor=request.user)
        if slot.is_booked:
            messages.error(request, 'No puedes eliminar un slot que ya está reservado.')
        else:
            slot.delete()
            messages.success(request, 'Slot eliminado correctamente.')
        return redirect('tutor_availability')

    def get(self, request, pk):
        return redirect('tutor_availability')


class TutorAvailabilityDeleteBlockView(TutorRequiredMixin, View):
    """Delete an empty AvailabilityBlock. Only allowed if it has 0 slots."""

    def post(self, request):
        block = _get_active_block(request.user)
        if not block:
            messages.error(request, 'No tienes un bloque activo.')
            return redirect('tutor_availability')
        if block.slot_count > 0:
            messages.error(request, 'No puedes eliminar un bloque que ya tiene slots. Elimina los slots primero.')
            return redirect('tutor_availability')
        block.delete()
        messages.success(request, 'Bloque cancelado. Puedes crear uno nuevo cuando quieras.')
        return redirect('tutor_availability')

    def get(self, request):
        return redirect('tutor_availability')


@login_required
def tutor_available_slots_api(request, tutor_id):
    """
    GET /api/tutors/<tutor_id>/available-slots/?weeks=4
    Returns the active block's current/future slots grouped by day,
    booked ones included so fully-booked days stay visible in the calendar.
    """


    try:
        tutor = User.objects.get(pk=tutor_id, user_type='tutor', is_active=True)
    except User.DoesNotExist:
        return JsonResponse({'error': 'Tutor no encontrado.'}, status=404)

    slots = get_available_slots(tutor, include_booked=True)

    day_names = ['Lunes', 'Martes', 'Miércoles', 'Jueves', 'Viernes', 'Sábado', 'Domingo']
    now_time = timezone.localtime().time()
    today = timezone.localdate()
    dates_map = {}
    for s in slots:
        d = s.slot_date.isoformat()
        if d not in dates_map:
            dates_map[d] = {
                'date': d,
                'day_name': day_names[s.slot_date.weekday()],
                'is_fully_booked': False,
                'slots': [],
            }
        is_expired = (s.slot_date == today and s.start_time < now_time)
        dates_map[d]['slots'].append({
            'slot_id': s.pk,
            'start_time': s.start_time.strftime('%H:%M'),
            'end_time': s.end_time.strftime('%H:%M'),
            'duration_minutes': s.duration_minutes,
            'is_booked': s.is_booked,
            'is_expired': is_expired,
        })

    result = list(dates_map.values())
    for day in result:
        day['is_fully_booked'] = all(s['is_booked'] or s['is_expired'] for s in day['slots'])

    return JsonResponse({'tutor_id': tutor_id, 'available_dates': result})
