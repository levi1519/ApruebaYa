// Page config (API URL, form field ids) comes from the inline bridge
// script in request_session.html via window.REQUEST_SESSION_CONFIG.
document.addEventListener('DOMContentLoaded', function() {
  const apiUrl = window.REQUEST_SESSION_CONFIG.apiUrl;
  const dateInput        = document.getElementById('available_date');
  const slotDateInput    = document.getElementById(window.REQUEST_SESSION_CONFIG.slotDateId);
  const slotHiddenInput  = document.getElementById(window.REQUEST_SESSION_CONFIG.slotFieldId);
  const slotSelect       = document.getElementById('slot_select');
  const datesContainer   = document.getElementById('available_dates_container');
  const dateHelp         = document.getElementById('available_date_help');
  const durationDisplay  = document.getElementById(window.REQUEST_SESSION_CONFIG.durationFieldId);

  const POLL_INTERVAL = 10000;

  let availableDates = {};
  let currentSelectedDate = '';
  let lastPayloadJson = '';

  // ── Helpers de display ──────────────────────────────────────────────────

  function updateDurationDisplay(slotId) {
    if (!slotId) {
      durationDisplay.value = 'Selecciona una fecha para calcular la duración';
      return;
    }
    const slotsForDate = availableDates[currentSelectedDate] || [];
    const slot = slotsForDate.find(s => s.slot_id === parseInt(slotId));
    if (!slot) return;

    const mins = slot.duration_minutes;
    const hrs  = Math.floor(mins / 60);
    const rem  = mins % 60;
    let label  = '';
    if (hrs > 0 && rem > 0) label = `${hrs}h ${rem}min (${mins} minutos)`;
    else if (hrs > 0)        label = `${hrs} hora${hrs > 1 ? 's' : ''} (${mins} minutos)`;
    else                     label = `${mins} minutos`;
    durationDisplay.value = label;
  }

  function setSlot(slotId) {
    slotHiddenInput.value = slotId || '';
    updateDurationDisplay(slotId);
  }

  // ── Select de horario ────────────────────────────────────────────────────

  function renderSlotSelect(slots) {
    slotSelect.innerHTML = '';

    if (!slots.length) {
      const opt = document.createElement('option');
      opt.value = '';
      opt.textContent = 'Selecciona una fecha para ver los horarios';
      slotSelect.appendChild(opt);
      slotSelect.disabled = true;
      return;
    }

    const placeholder = document.createElement('option');
    placeholder.value = '';
    placeholder.textContent = '-- Elige un horario --';
    placeholder.disabled = true;
    slotSelect.appendChild(placeholder);

    slots.forEach(slot => {
      const opt = document.createElement('option');
      opt.value = slot.slot_id;
      if (slot.is_expired) {
        opt.textContent = `${slot.start_time}–${slot.end_time} (Caducado)`;
        opt.disabled = true;
      } else {
        opt.textContent = `${slot.start_time}–${slot.end_time}` + (slot.is_booked ? ' (Ocupado)' : '');
        opt.disabled = !!slot.is_booked;
      }
      slotSelect.appendChild(opt);
    });

    slotSelect.disabled = false;
  }

  slotSelect.addEventListener('change', function() {
    setSlot(this.value);
  });

  // ── Validación al submit ────────────────────────────────────────────────

  function validateSessionForm(e) {
    if (!slotHiddenInput.value) {
      e.preventDefault();
      alert('Por favor selecciona una fecha y horario disponible antes de enviar.');
      return false;
    }
    if (!slotDateInput.value) {
      e.preventDefault();
      alert('Por favor selecciona una fecha disponible antes de enviar.');
      return false;
    }
    return true;
  }
  // Exponer para el atributo onsubmit del form
  window.validateSessionForm = validateSessionForm;

  // ── Renderizado de fechas ───────────────────────────────────────────────

  function setFormState(enabled) {
    if (!enabled) {
      setSlot('');
      renderSlotSelect([]);
    }
  }

  function formatDateLabel(dateStr) {
    const date = new Date(`${dateStr}T00:00:00`);
    return date.toLocaleDateString('es-ES', {
      weekday: 'short',
      day: '2-digit',
      month: '2-digit',
    });
  }

  function renderAvailableDates(dates) {
    if (!dates.length) {
      datesContainer.innerHTML = `
        <div class="p-3 rounded-3"
             style="background:hsla(0,0%,100%,.05);border:1px dashed var(--ay-border);color:var(--ay-text-muted);">
          No hay fechas disponibles por el momento. El tutor debe configurar horarios para que puedas solicitar una clase.
        </div>
      `;
      dateHelp.textContent = 'No hay fechas disponibles por ahora.';
      setFormState(false);
      return;
    }

    datesContainer.innerHTML = '';
    dates.forEach(day => {
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'btn btn-sm ' + (day.is_fully_booked ? 'date-btn-full' : 'date-btn-available');
      button.style.minWidth = '120px';
      button.disabled = !!day.is_fully_booked;
      button.title = day.is_fully_booked
        ? 'Todos los horarios de este día ya están reservados'
        : 'Día con disponibilidad';
      button.innerHTML = formatDateLabel(day.date) +
        '<span class="date-status-dot ' + (day.is_fully_booked ? 'dot-full' : 'dot-free') + '"></span>';
      button.dataset.dateValue = day.date;

      if (!day.is_fully_booked) {
        button.addEventListener('click', function() {
          selectAvailableDate(this.dataset.dateValue);
        });
      }

      datesContainer.appendChild(button);
      availableDates[day.date] = day.slots;
    });

    dateInput.min = dates[0].date;
    dateInput.max = dates[dates.length - 1].date;

    // Restaurar selección si el formulario rebotó (POST fallido)
    if (window._preselected_date && availableDates[window._preselected_date]) {
      selectAvailableDate(window._preselected_date);
    }
  }

  function updateDateButtons() {
    Array.from(datesContainer.querySelectorAll('button')).forEach(button => {
      button.classList.toggle('active', button.dataset.dateValue === currentSelectedDate);
    });
  }

  function selectAvailableDate(dateValue) {
    if (!availableDates[dateValue]) {
      dateHelp.textContent = 'La fecha seleccionada no es válida. Elige una fecha marcada.';
      setFormState(false);
      slotDateInput.value = '';
      return;
    }

    currentSelectedDate = dateValue;
    dateInput.value     = dateValue;
    slotDateInput.value = dateValue;
    updateDateButtons();
    assignSlotForDate(dateValue);

    const slots = availableDates[dateValue] || [];
    const allBooked = slots.length > 0 && slots.every(s => s.is_booked);
    if (allBooked) {
      dateHelp.textContent = 'Todos los horarios de esta fecha ya están ocupados. Por favor elige otra fecha.';
    } else {
      dateHelp.textContent = 'Horario asignado automáticamente para esta fecha. Si hay más de uno, puedes cambiarlo en el selector.';
    }
  }

  // ── Asignación de horario para una fecha ────────────────────────────────

  function assignSlotForDate(dateValue) {
    const slots = availableDates[dateValue] || [];

    if (!slots.length) {
      setSlot('');
      renderSlotSelect([]);
      return;
    }

    renderSlotSelect(slots);

    // Restaurar preselección de formulario rebotado (POST fallido)
    if (window._preselected_slot && window._preselected_date === dateValue) {
      const preId = window._preselected_slot;
      window._preselected_slot = null;
      window._preselected_date = null;
      slotSelect.value = preId;
      setSlot(preId);
      return;
    }

    const freeSlots = slots.filter(s => !s.is_booked && !s.is_expired);
    const defaultSlot = freeSlots[0] || null;

    if (defaultSlot) {
      slotSelect.value = String(defaultSlot.slot_id);
      setSlot(defaultSlot.slot_id);
    } else {
      slotSelect.value = '';
      setSlot('');
    }
  }

  dateInput.addEventListener('input', function() {
    if (this.value) selectAvailableDate(this.value);
  });

  // ── Carga inicial y refresco periódico ──────────────────────────────────

  function fetchAvailableDates() {
    fetch(`${apiUrl}?weeks=4`, { credentials: 'same-origin' })
      .then(response => response.ok ? response.json() : Promise.reject('Error cargando disponibilidad'))
      .then(data => {
        const dates = data.available_dates || [];
        const payloadJson = JSON.stringify(dates);
        const isFirstLoad = lastPayloadJson === '';
        // Skip the re-render when nothing changed, so an open slot
        // dropdown isn't collapsed and focus isn't stolen every cycle.
        if (!isFirstLoad && payloadJson === lastPayloadJson) return;
        lastPayloadJson = payloadJson;

        const prevDate = currentSelectedDate;
        const prevSlot = slotHiddenInput.value;

        // Drop stale keys so removed dates can't stay selectable.
        availableDates = {};
        renderAvailableDates(dates);

        if (isFirstLoad || !prevDate) return;

        if (availableDates[prevDate]) {
          selectAvailableDate(prevDate);
          // Re-apply the student's manual slot choice; without this,
          // assignSlotForDate silently reverts to the first free slot.
          const kept = availableDates[prevDate].find(
            s => String(s.slot_id) === String(prevSlot) && !s.is_booked && !s.is_expired
          );
          if (kept) {
            slotSelect.value = prevSlot;
            setSlot(prevSlot);
          }
        } else {
          currentSelectedDate = '';
          slotDateInput.value = '';
          setSlot('');
          renderSlotSelect([]);
          dateHelp.textContent = 'La disponibilidad para la fecha que habías elegido ya no está disponible. Por favor elige otra fecha.';
        }
      })
      .catch(() => {
        datesContainer.innerHTML = '<div class="text-danger">No se pudo cargar las fechas disponibles. Intenta recargar la página.</div>';
        setFormState(false);
      });
  }

  fetchAvailableDates();
  setInterval(fetchAvailableDates, POLL_INTERVAL);
});

// ── Formato visual de tarjeta (bloques de 4 dígitos) ──────────────────────
document.addEventListener('DOMContentLoaded', function() {
  var cardInput = document.getElementById('card_number_input');
  if (cardInput) {
    cardInput.addEventListener('input', function(e) {
      var digitsOnly = e.target.value.replace(/\D/g, '').slice(0, 16);
      var formatted = digitsOnly.replace(/(.{4})/g, '$1 ').trim();
      e.target.value = formatted;
    });
  }

  // ── Formato MM/AA para fecha de caducidad ────────────────────────────────
  var expiryInput = document.getElementById('card_expiry_input');
  if (expiryInput) {
    expiryInput.addEventListener('input', function(e) {
      var digitsOnly = e.target.value.replace(/\D/g, '').slice(0, 4);
      var formatted = digitsOnly;
      if (digitsOnly.length >= 3) {
        formatted = digitsOnly.slice(0, 2) + '/' + digitsOnly.slice(2);
      }
      e.target.value = formatted;
    });
  }

  // ── Solo dígitos para CVC ────────────────────────────────────────────────
  var cvcInput = document.getElementById('card_cvc_input');
  if (cvcInput) {
    cvcInput.addEventListener('input', function(e) {
      e.target.value = e.target.value.replace(/\D/g, '').slice(0, 3);
    });
  }
});
