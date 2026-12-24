// Page config (question count, delete URL template with a /0/ placeholder)
// is provided by the inline bridge script via window.MANUAL_CREATE_CONFIG.
// Native unsaved-changes warning while a draft with saved questions exists.
// suppressUnloadWarning skips the prompt for the page's own post-save reload
// and for intentional navigations (publish / discard form submissions).
var hasSavedQuestions = window.MANUAL_CREATE_CONFIG.questionCount > 0;
var suppressUnloadWarning = false;

window.addEventListener('beforeunload', function(e) {
  if (hasSavedQuestions && !suppressUnloadWarning) {
    e.preventDefault();
    e.returnValue = '';
  }
});

document.querySelectorAll('form').forEach(function(f) {
  if (f.id !== 'question-form') {
    f.addEventListener('submit', function(e) {
      if (!e.defaultPrevented) suppressUnloadWarning = true;
    });
  }
});

function getCsrfToken() {
  return document.querySelector('[name=csrfmiddlewaretoken]').value;
}

const MANUAL_IMAGE_SLOTS = {
  image:          {preview: 'manual-preview-image',    button: 'manual-remove-image'},
  option_a_image: {preview: 'manual-preview-option-a', button: 'manual-remove-option-a'},
  option_b_image: {preview: 'manual-preview-option-b', button: 'manual-remove-option-b'},
  option_c_image: {preview: 'manual-preview-option-c', button: 'manual-remove-option-c'},
  option_d_image: {preview: 'manual-preview-option-d', button: 'manual-remove-option-d'},
};

// Slot state as the page was served, captured before the first client-side
// preview overwrites it, so an unsaved selection can be undone.
const manualOriginalPreview = {};

function manualFileInput(fieldName) {
  return fieldName === 'image'
    ? document.getElementById('q-image')
    : document.querySelector('input[name="' + fieldName + '"]');
}

function rememberManualOriginal(fieldName) {
  if (fieldName in manualOriginalPreview) return;
  const slot = MANUAL_IMAGE_SLOTS[fieldName];
  const img = slot ? document.getElementById(slot.preview) : null;
  const btn = slot ? document.getElementById(slot.button) : null;
  manualOriginalPreview[fieldName] = {
    src: img ? img.getAttribute('src') || '' : '',
    shown: img ? img.style.display === 'block' : false,
    btnShown: btn ? btn.style.display !== 'none' : false,
  };
}

function previewManualImage(fieldName, inputEl) {
  const file = inputEl.files[0];
  if (!file) return;
  const slot = MANUAL_IMAGE_SLOTS[fieldName];
  if (!slot) return;
  rememberManualOriginal(fieldName);
  const img = document.getElementById(slot.preview);
  if (img) {
    img.src = URL.createObjectURL(file);
    img.style.display = 'block';
  }
  const btn = document.getElementById(slot.button);
  if (btn) btn.style.display = 'inline-block';
}

function markManualImageForDeletion(fieldName, btnEl) {
  const slot = MANUAL_IMAGE_SLOTS[fieldName];
  const img = slot ? document.getElementById(slot.preview) : null;
  const fileInput = manualFileInput(fieldName);
  const hasStagedFile = !!(fileInput && fileInput.files && fileInput.files[0]);
  if (fileInput) fileInput.value = '';

  if (hasStagedFile) {
    // Undoing a selection that was never saved: revert to the slot's
    // server-rendered state and leave delete_images untouched, since there
    // is no stored image to remove.
    const original = manualOriginalPreview[fieldName];
    if (img) {
      img.src = original ? original.src : '';
      img.style.display = original && original.shown ? 'block' : 'none';
    }
    btnEl.style.display = original && original.btnShown ? 'inline-block' : 'none';
    return;
  }

  if (img) { img.style.display = 'none'; img.src = ''; }
  let hidden = document.querySelector('input[name="delete_images"][value="' + fieldName + '"]');
  if (!hidden) {
    hidden = document.createElement('input');
    hidden.type = 'hidden';
    hidden.name = 'delete_images';
    hidden.value = fieldName;
    document.getElementById('question-form').appendChild(hidden);
  }
  btnEl.style.display = 'none';
}

function cancelEdit() {
  window.location.search = '';
}

function editQuestion(pk) {
  const card = document.getElementById('question-card-' + pk);
  if (!card) return;

  // En un sistema real, cargaríamos los datos vía fetch.
  // Por simplicidad, hacemos un POST a la misma vista con el pk.
  // Aquí asumimos que el servidor recarga la página con los datos.
  // Para una experiencia real, se haría vía fetch GET del detalle.
  
  // Implementación simplificada: recargar la página con ?edit=pk
  window.location.search = '?edit=' + pk;
}

async function deleteQuestion(pk) {
  if (!confirm('¿Eliminar esta pregunta?')) return;
  
  const response = await fetch(window.MANUAL_CREATE_CONFIG.deleteUrlTemplate.replace('/0/', '/' + pk + '/'), {
    method: 'POST',
    headers: {
      'X-CSRFToken': getCsrfToken(),
      'X-Requested-With': 'XMLHttpRequest'
    }
  });
  
  const data = await response.json();
  if (data.ok) {
    const card = document.getElementById('question-card-' + pk);
    if (card) card.remove();
    updateCounter(data.question_count);
    if (data.question_count === 0) {
      document.getElementById('questions-list').innerHTML = 
        '<p style="color:var(--ay-text-muted);">Aún no has guardado preguntas. Empieza arriba ↑</p>';
    }
  }
}

function updateCounter(count) {
  document.getElementById('question-counter').textContent = count;
  const pct = Math.min((count / 30) * 100, 100);
  document.getElementById('progress-fill').style.width = pct + '%';
  const publishContainer = document.getElementById('publish-container');
  if (publishContainer) {
    publishContainer.style.display = (count === 30) ? 'block' : 'none';
  }
}

function confirmPublish() {
  const count = parseInt(document.getElementById('question-counter').textContent);
  if (count !== 30) {
    alert('El simulacro debe tener exactamente 30 preguntas para publicar. Actualmente tiene ' + count + '.');
    return false;
  }
  return confirm('¿Publicar simulacro con ' + count + ' preguntas?');
}

// Manejar submit del form vía fetch para no recargar
document.getElementById('question-form').addEventListener('submit', async function(e) {
  e.preventDefault();
  const form = e.target;
  const formData = new FormData(form);
  
  let data;
  try {
    const response = await fetch(form.action, {
      method: 'POST',
      body: formData,
      headers: {
        'X-CSRFToken': getCsrfToken(),
        'X-Requested-With': 'XMLHttpRequest'
      }
    });
    data = await response.json();
  } catch (err) {
    alert('No se pudo guardar la pregunta. Revisa tu conexión e inténtalo de nuevo.');
    return;
  }

  if (data.ok) {
    updateCounter(data.question_count);
    // (this reload is not an abandonment — skip the beforeunload prompt)
    suppressUnloadWarning = true;
    // reload() would keep ?edit=<pk> and reopen edit mode for the question
    // just saved; clearing the query string reloads into the blank form.
    window.location.search = '';
  } else {
    alert('Errores: ' + (data.errors || []).join('\n'));
  }
});
