// Page config (URLs, proxy endpoint) is provided by the inline bridge
// script in tutor_session_history.html via window.SESSION_HISTORY_CONFIG.
// ─────────────────────────────────────────────────────────────
// FORM A — URLs de sesión (AJAX)
// ─────────────────────────────────────────────────────────────
function toggleFormA(sessionPk) {
  var readonlyDiv = document.getElementById('form-a-readonly-' + sessionPk);
  var form = document.getElementById('form-a-' + sessionPk);
  if (readonlyDiv) readonlyDiv.classList.add('d-none');
  if (form) form.classList.remove('d-none');
}

function submitFormA(event, sessionPk) {
  event.preventDefault();
  var form = event.target;
  var formData = new FormData(form);
  fetch(form.action, {
    method: 'POST',
    body: formData,
    headers: { 'X-Requested-With': 'XMLHttpRequest' }
  })
  .then(function(r) { return r.json(); })
  .then(function(data) {
    if (data.ok) {
      // Recargar para mostrar modo read-only actualizado
      window.location.reload();
    } else {
      alert(data.error || 'Error al guardar URLs');
    }
  })
  .catch(function() {
    // Fallback: enviar normalmente
    form.submit();
  });
  return false;
}

// ─────────────────────────────────────────────────────────────
// FORM B — PDFs (drag-drop + AJAX delete)
// ─────────────────────────────────────────────────────────────
var sessionFiles = {};

function handleFiles(newFiles, sessionPk) {
  if (!sessionFiles[sessionPk]) sessionFiles[sessionPk] = new DataTransfer();
  var dt = sessionFiles[sessionPk];
  var maxFiles = 5;
  var existingCount = parseInt(document.getElementById('pdf-counter-' + sessionPk).textContent.match(/\d+/)[0]) || 0;
  var slotsLeft = maxFiles - existingCount - dt.files.length;

  for (var i = 0; i < newFiles.length && i < slotsLeft; i++) {
    var exists = false;
    for (var j = 0; j < dt.files.length; j++) {
      if (dt.files[j].name === newFiles[i].name) { exists = true; break; }
    }
    if (!exists) dt.items.add(newFiles[i]);
  }
  document.getElementById('material-input-' + sessionPk).files = dt.files;
  renderFileList(sessionPk);
}

function handleDrop(e, sessionPk) {
  e.preventDefault();
  e.target.style.borderColor = 'var(--ay-border)';
  handleFiles(e.dataTransfer.files, sessionPk);
}

function removeFile(name, sessionPk) {
  var dt = new DataTransfer();
  var files = sessionFiles[sessionPk].files;
  for (var i = 0; i < files.length; i++) {
    if (files[i].name !== name) dt.items.add(files[i]);
  }
  sessionFiles[sessionPk] = dt;
  document.getElementById('material-input-' + sessionPk).files = dt.files;
  renderFileList(sessionPk);
}

function renderFileList(sessionPk) {
  var container = document.getElementById('file-items-' + sessionPk);
  var wrap = document.getElementById('file-list-' + sessionPk);
  var dt = sessionFiles[sessionPk];
  container.innerHTML = '';
  if (!dt || dt.files.length === 0) { wrap.style.display = 'none'; return; }
  wrap.style.display = 'block';
  for (var i = 0; i < dt.files.length; i++) {
    var f = dt.files[i];
    var sizeMB = (f.size / 1024 / 1024).toFixed(2);
    var item = document.createElement('div');
    item.style.cssText = 'display:flex;align-items:center;justify-content:space-between;' +
      'padding:8px 12px;margin-bottom:4px;border-radius:6px;' +
      'background:var(--ay-surface);border:1px solid var(--ay-border);';
    item.innerHTML =
      '<div style="display:flex;align-items:center;gap:8px;">' +
        '<span>📄</span>' +
        '<div>' +
          '<p style="margin:0;font-size:.82rem;font-weight:600;color:var(--ay-text);">' + f.name + '</p>' +
          '<p style="margin:0;font-size:.72rem;color:var(--ay-text-muted);">' + sizeMB + ' MB</p>' +
        '</div>' +
      '</div>' +
      '<button type="button" onclick="removeFile(\'' + f.name.replace(/'/g, "\\'") + '\', ' + sessionPk + ')" ' +
        'style="background:none;border:none;color:var(--ay-danger);cursor:pointer;font-size:1rem;">✕</button>';
    container.appendChild(item);
  }
}

function submitFormB(event, sessionPk) {
  var dt = sessionFiles[sessionPk];
  if (!dt || dt.files.length === 0) {
    alert('Selecciona al menos un archivo PDF.');
    return false;
  }
  return true;
}

function deletePdf(materialPk, sessionPk) {
  if (!confirm('¿Eliminar este PDF?')) return;
  var url = window.SESSION_HISTORY_CONFIG.materialDeleteUrlTemplate.replace('0', materialPk);
  fetch(url, {
    method: 'POST',
    headers: {
      'X-CSRFToken': document.querySelector('[name=csrfmiddlewaretoken]').value,
      'X-Requested-With': 'XMLHttpRequest'
    }
  })
  .then(function(r) { return r.json(); })
  .then(function(data) {
    if (data.ok) {
      var item = document.getElementById('pdf-item-' + materialPk);
      if (item) item.remove();
      var counter = document.getElementById('pdf-counter-' + sessionPk);
      if (counter) counter.textContent = '(' + data.remaining + '/5)';
      // Si bajó de 5, recargar para mostrar el drop zone
      if (data.remaining < 5) {
        window.location.reload();
      }
    } else {
      alert('Error al eliminar el PDF');
    }
  })
  .catch(function() { alert('Error de red al eliminar'); });
}

// ─────────────────────────────────────────────────────────────
// Simulacro — mostrar/ocultar formularios de generación
// ─────────────────────────────────────────────────────────────

const PROMPT_SUGGESTIONS = {
  "Enfoque": [
    "Enfócate en", "Prioriza preguntas sobre", "Evita repetir temas de sesiones anteriores",
    "Cubre de forma equilibrada", "Profundiza en los conceptos más difíciles de"
  ],
  "Tipo de pregunta": [
    "Incluye preguntas de aplicación práctica", "Incluye preguntas teóricas/definición",
    "Incluye casos de código real", "Incluye problemas paso a paso",
    "Evita preguntas de memorización pura"
  ],
  "Dificultad": [
    "Dificultad progresiva (fácil a difícil)", "Mantén dificultad media-alta",
    "Incluye al menos 2 preguntas de repaso básico"
  ],
  "Opciones incorrectas": [
    "Que las opciones incorrectas parezcan creíbles, no obvias", "Basa las opciones incorrectas en errores comunes que los estudiantes cometen",
    "Evita opciones absurdas o claramente falsas"
  ],
  "Explicaciones": [
    "Explica el porqué de la respuesta correcta", "Explica también por qué las otras opciones son incorrectas",
    "Usa lenguaje claro, sin jerga innecesaria"
  ]
};

let activePromptPanel = null;

function showPromptSuggestions(textarea) {
  closePromptSuggestions();

  const panel = document.createElement('div');
  panel.className = 'prompt-suggest-panel';
  panel.style.cssText =
    'position:absolute;z-index:50;background:var(--ay-surface-2);' +
    'border:1px solid var(--ay-primary);border-radius:8px;padding:10px;' +
    'width:220px;max-width:calc(100vw - 32px);max-height:280px;overflow-y:auto;box-shadow:0 4px 12px rgba(0,0,0,0.25);';

  const wrapper = textarea.closest('.prompt-suggest-wrapper');
  const wrapperRect = wrapper.getBoundingClientRect();
  const textareaRect = textarea.getBoundingClientRect();

  panel.style.top = (textareaRect.top - wrapperRect.top) + 'px';
  panel.style.left = (textareaRect.right - wrapperRect.left + 8) + 'px';

  for (const [category, items] of Object.entries(PROMPT_SUGGESTIONS)) {
    const catLabel = document.createElement('p');
    catLabel.style.cssText = 'font-size:0.68rem;font-weight:700;text-transform:uppercase;letter-spacing:.5px;color:var(--ay-primary);margin:6px 0 4px;';
    catLabel.textContent = category;
    panel.appendChild(catLabel);

    items.forEach(function(text) {
      const chip = document.createElement('button');
      chip.type = 'button';
      chip.textContent = text;
      chip.style.cssText =
        'display:block;width:100%;text-align:left;background:var(--ay-surface);' +
        'border:1px solid var(--ay-border);color:var(--ay-text);font-size:0.78rem;' +
        'padding:5px 8px;margin-bottom:3px;border-radius:6px;cursor:pointer;';
      chip.onmouseenter = function() { chip.style.background = 'var(--ay-primary-20)'; };
      chip.onmouseleave = function() { chip.style.background = 'var(--ay-surface)'; };
      chip.onclick = function(e) {
        e.preventDefault();
        insertPromptSuggestion(textarea, text);
      };
      panel.appendChild(chip);
    });
  }

  wrapper.appendChild(panel);
  activePromptPanel = panel;
}

function insertPromptSuggestion(textarea, text) {
  const current = textarea.value;
  const needsSpace = current.length > 0 && !current.endsWith(' ');
  textarea.value = current + (needsSpace ? ' ' : '') + text + ' ';
  textarea.focus();
  textarea.setSelectionRange(textarea.value.length, textarea.value.length);
  autoGrowTextarea(textarea);
}

function autoGrowTextarea(textarea) {
  textarea.style.height = 'auto';
  const maxHeight = 160;
  const newHeight = Math.min(textarea.scrollHeight, maxHeight);
  textarea.style.height = newHeight + 'px';
  textarea.style.overflowY = textarea.scrollHeight > maxHeight ? 'auto' : 'hidden';
  const wrapper = textarea.closest('.prompt-suggest-wrapper');
  const counter = wrapper.querySelector('[id^="char-count-"]');
  if (counter) {
    counter.textContent = textarea.value.length + '/500';
  }
}

function closePromptSuggestions() {
  if (activePromptPanel) {
    activePromptPanel.remove();
    activePromptPanel = null;
  }
}

document.addEventListener('click', function(e) {
  if (activePromptPanel && !e.target.closest('.prompt-suggest-wrapper')) {
    closePromptSuggestions();
  }
});

document.addEventListener('keydown', function(e) {
  if (e.key === 'Escape' && activePromptPanel) {
    closePromptSuggestions();
  }
});

function showAIGenForm(sessionPk) {
  var form = document.getElementById('ai-gen-form-' + sessionPk);
  if (form) form.classList.remove('d-none');
}
function hideAIGenForm(sessionPk) {
  var form = document.getElementById('ai-gen-form-' + sessionPk);
  if (form) form.classList.add('d-none');
}
function showRegenerateForm(sessionPk) {
  var form = document.getElementById('regenerate-form-' + sessionPk);
  if (form) form.classList.remove('d-none');
}
function hideRegenerateForm(sessionPk) {
  var form = document.getElementById('regenerate-form-' + sessionPk);
  if (form) form.classList.add('d-none');
}

// ─────────────────────────────────────────────────────────────
// SSE — Live generation progress via ai_proxy
// ─────────────────────────────────────────────────────────────
(function() {
  var proxyUrl = window.SESSION_HISTORY_CONFIG.aiProxyUrl;
  if (!proxyUrl) return;

  var containers = document.querySelectorAll('[data-simulator-generating="true"]');
  containers.forEach(function(container) {
    var pk = container.getAttribute('data-simulator-pk');
    var statusEl = container.querySelector('.generation-status-text');
    if (!pk || !statusEl) return;

    function connectStage(stage) {
      var es = new EventSource(proxyUrl + '/events/' + stage + '-' + pk);

      es.onmessage = function(e) {
        try {
          var data = JSON.parse(e.data);
        } catch(err) {
          return;
        }

        if (data.status === 'done') {
          if (stage === 'gen') {
            statusEl.textContent = '🔍 Auditando preguntas…';
            es.close();
            connectStage('audit');
          } else {
            statusEl.textContent = '✅ Simulacro listo — recargando…';
            es.close();
            window.location.reload();
          }
        } else if (data.status === 'failed') {
          statusEl.textContent = '❌ Error: ' + (data.error || 'Falló la generación');
          es.close();
          setTimeout(function() { window.location.reload(); }, 3000);
        }
      };

      es.onerror = function() {
        statusEl.textContent = '⚠️ Reconectando…';
      };
    }

    connectStage('gen');
  });
})();

// ─────────────────────────────────────────────────────────────
// Fallback poll — safety net when the SSE stream misses the
// terminal event (proxy restart, evicted replay, dead channel).
// ─────────────────────────────────────────────────────────────
(function() {
  var POLL_INTERVAL = 5000;
  var containers = document.querySelectorAll('[data-simulator-generating="true"]');
  if (!containers.length) return;

  function poll() {
    containers.forEach(function(container) {
      var pk = container.getAttribute('data-simulator-pk');
      if (!pk) return;
      fetch('/simulators/' + pk + '/generation-status/')
        .then(function(r) { return r.ok ? r.json() : null; })
        .then(function(data) {
          if (data && data.generation_status && data.generation_status !== 'generating') {
            window.location.reload();
          }
        })
        .catch(function() {});
    });
  }

  setInterval(poll, POLL_INTERVAL);
})();
