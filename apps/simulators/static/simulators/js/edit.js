// Page config (inline-edit/delete URL templates with a /0/ placeholder pk)
// is provided by the inline bridge script via window.SIM_EDIT_CONFIG.
const IMAGE_FIELD_BY_SLOT = {
  statement: 'image', a: 'option_a_image', b: 'option_b_image',
  c: 'option_c_image', d: 'option_d_image',
};
const SLOT_BY_IMAGE_FIELD = {
  image: 'statement', option_a_image: 'a', option_b_image: 'b',
  option_c_image: 'c', option_d_image: 'd',
};

// Pre-edit state per open question, used to undo a cancelled edit.
const editSnapshots = {};
const openEditForms = new Set();
let suppressEditUnloadWarning = false;

function getCsrfToken() {
  return document.querySelector('[name=csrfmiddlewaretoken]').value;
}

function editTextFieldIds(pk) {
  return ['edit-statement-' + pk, 'edit-opt-a-' + pk, 'edit-opt-b-' + pk,
          'edit-opt-c-' + pk, 'edit-opt-d-' + pk, 'edit-correct-' + pk,
          'edit-difficulty-' + pk, 'edit-topic-' + pk, 'edit-explanation-' + pk];
}

function slotIds(pk, slot) {
  if (slot === 'statement') {
    return {
      input: 'edit-statement-image-' + pk,
      preview: 'edit-statement-image-preview-' + pk,
      button: 'edit-remove-statement-image-' + pk,
    };
  }
  return {
    input: 'edit-opt-' + slot + '-image-' + pk,
    preview: 'edit-opt-' + slot + '-image-preview-' + pk,
    button: 'edit-remove-opt-' + slot + '-image-' + pk,
  };
}

function snapshotEdit(pk) {
  const texts = {};
  editTextFieldIds(pk).forEach(function(id) {
    const el = document.getElementById(id);
    if (el) texts[id] = el.value;
  });
  const images = {};
  Object.keys(IMAGE_FIELD_BY_SLOT).forEach(function(slot) {
    const ids = slotIds(pk, slot);
    const preview = document.getElementById(ids.preview);
    const btn = document.getElementById(ids.button);
    images[slot] = {
      src: preview ? preview.getAttribute('src') || '' : '',
      shown: preview ? preview.style.display === 'block' : false,
      btnShown: btn ? btn.style.display !== 'none' : false,
    };
  });
  const hidden = document.getElementById('edit-delete-images-' + pk);
  editSnapshots[pk] = {texts: texts, images: images, deleteImages: hidden ? hidden.value : ''};
}

function restoreSlot(pk, slot, state) {
  const ids = slotIds(pk, slot);
  const input = document.getElementById(ids.input);
  if (input) input.value = '';
  const preview = document.getElementById(ids.preview);
  if (preview) {
    preview.src = state ? state.src : '';
    preview.style.display = state && state.shown ? 'block' : 'none';
  }
  const btn = document.getElementById(ids.button);
  if (btn) btn.style.display = state && state.btnShown ? 'inline-block' : 'none';
}

function toggleEdit(pk) {
  const form = document.getElementById('edit-form-' + pk);
  const card = document.getElementById('question-' + pk);
  const isOpening = form.style.display !== 'block';
  if (isOpening) snapshotEdit(pk);
  const readOnlyBlocks = card.querySelectorAll('.sim-q-body, .sim-options-grid, .sim-explanation');
  readOnlyBlocks.forEach(function(el) { el.style.display = isOpening ? 'none' : ''; });
  form.style.display = isOpening ? 'block' : 'none';
  if (isOpening) {
    openEditForms.add(pk);
  } else {
    openEditForms.delete(pk);
  }
}

// Cancel is a separate path from toggleEdit so that closing the form after a
// successful save does not roll the just-saved values back on screen.
function cancelEdit(pk) {
  const snap = editSnapshots[pk];
  if (snap) {
    Object.keys(snap.texts).forEach(function(id) {
      const el = document.getElementById(id);
      if (el) el.value = snap.texts[id];
    });
    Object.keys(snap.images).forEach(function(slot) {
      restoreSlot(pk, slot, snap.images[slot]);
    });
    const hidden = document.getElementById('edit-delete-images-' + pk);
    if (hidden) hidden.value = snap.deleteImages;
  }
  toggleEdit(pk);
}

function previewImage(pk, letter, inputEl) {
  const file = inputEl.files[0];
  if (!file) return;
  const ids = slotIds(pk, letter);
  const img = document.getElementById(ids.preview);
  if (img) {
    img.src = URL.createObjectURL(file);
    img.style.display = 'block';
  }
  const btn = document.getElementById(ids.button);
  if (btn) btn.style.display = 'inline-block';
}

function markImageForDeletion(pk, fieldName, btnEl) {
  const slot = SLOT_BY_IMAGE_FIELD[fieldName];
  const ids = slotIds(pk, slot);
  const input = document.getElementById(ids.input);
  const hasStagedFile = !!(input && input.files && input.files[0]);
  if (input) input.value = '';
  const preview = document.getElementById(ids.preview);

  if (hasStagedFile) {
    // Undoing a selection that was never saved: revert to whatever the slot
    // showed before this edit session and leave delete_images untouched,
    // since there is no stored image to remove.
    const snap = editSnapshots[pk];
    const state = snap ? snap.images[slot] : null;
    if (preview) {
      preview.src = state ? state.src : '';
      preview.style.display = state && state.shown ? 'block' : 'none';
    }
    btnEl.style.display = state && state.btnShown ? 'inline-block' : 'none';
    return;
  }

  if (preview) {
    preview.style.display = 'none';
    preview.src = '';
  }
  const hidden = document.getElementById('edit-delete-images-' + pk);
  if (hidden) {
    const current = hidden.value ? hidden.value.split(',') : [];
    if (!current.includes(fieldName)) current.push(fieldName);
    hidden.value = current.join(',');
  }
  btnEl.style.display = 'none';
}

async function saveEdit(pk) {
  const formData = new FormData();
  formData.append('statement', document.getElementById('edit-statement-' + pk).value);
  formData.append('option_a', document.getElementById('edit-opt-a-' + pk).value);
  formData.append('option_b', document.getElementById('edit-opt-b-' + pk).value);
  formData.append('option_c', document.getElementById('edit-opt-c-' + pk).value);
  formData.append('option_d', document.getElementById('edit-opt-d-' + pk).value);
  formData.append('correct_option', document.getElementById('edit-correct-' + pk).value);
  formData.append('difficulty', document.getElementById('edit-difficulty-' + pk).value);
  formData.append('topic_tag', document.getElementById('edit-topic-' + pk).value);
  formData.append('explanation', document.getElementById('edit-explanation-' + pk).value);

  const statementImg = document.getElementById('edit-statement-image-' + pk);
  if (statementImg && statementImg.files[0]) formData.append('image', statementImg.files[0]);
  ['a','b','c','d'].forEach(function(letter) {
    const fileInput = document.getElementById('edit-opt-' + letter + '-image-' + pk);
    if (fileInput && fileInput.files[0]) formData.append('option_' + letter + '_image', fileInput.files[0]);
  });

  const deleteHidden = document.getElementById('edit-delete-images-' + pk);
  if (deleteHidden && deleteHidden.value) {
    deleteHidden.value.split(',').forEach(function(field) {
      formData.append('delete_images', field);
    });
  }

  let result;
  try {
    const response = await fetch(window.SIM_EDIT_CONFIG.editUrlTemplate.replace('/0/', '/' + pk + '/'), {
      method: 'POST',
      headers: { 'X-CSRFToken': getCsrfToken(), 'X-Requested-With': 'XMLHttpRequest' },
      body: formData,
    });
    result = await response.json();
  } catch (err) {
    alert('No se pudo guardar la pregunta. Revisa tu conexión e inténtalo de nuevo.');
    return;
  }

  if (result.ok) {
    delete editSnapshots[pk];
    toggleEdit(pk);
    suppressEditUnloadWarning = true;
    window.location.reload();
  } else {
    alert('Error: ' + (result.error || 'No se pudo guardar'));
  }
}

async function deleteQuestion(pk) {
  if (!confirm('¿Eliminar esta pregunta?')) return;

  let data;
  try {
    const response = await fetch(window.SIM_EDIT_CONFIG.deleteUrlTemplate.replace('/0/', '/' + pk + '/'), {
      method: 'POST',
      headers: {
        'X-CSRFToken': getCsrfToken(),
        'X-Requested-With': 'XMLHttpRequest'
      }
    });
    data = await response.json();
  } catch (err) {
    alert('No se pudo eliminar la pregunta. Revisa tu conexión e inténtalo de nuevo.');
    return;
  }

  if (data.ok) {
    openEditForms.delete(pk);
    delete editSnapshots[pk];
    document.getElementById('question-' + pk).remove();
  }
}

window.addEventListener('beforeunload', function(e) {
  if (openEditForms.size > 0 && !suppressEditUnloadWarning) {
    e.preventDefault();
    e.returnValue = '';
  }
});

// Manejar submit de agregar pregunta vía fetch
document.getElementById('add-question-form').addEventListener('submit', async function(e) {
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
    alert('No se pudo agregar la pregunta. Revisa tu conexión e inténtalo de nuevo.');
    return;
  }

  if (data.ok) {
    form.reset();
    suppressEditUnloadWarning = true;
    window.location.reload();
  } else {
    alert('Errores: ' + (data.errors || []).join('\n'));
  }
});
