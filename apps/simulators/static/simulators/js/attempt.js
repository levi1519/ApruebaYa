// Page config (save URL, CSRF token, answer/option maps) is provided by the
// inline bridge script in attempt.html via window.ATTEMPT_CONFIG.
var total = window.ATTEMPT_CONFIG.totalQuestions;
var progressFill = document.getElementById('progress-fill');
var progressText = document.getElementById('progress-text');
var SAVE_URL = window.ATTEMPT_CONFIG.saveUrl;
var CSRF_TOKEN = window.ATTEMPT_CONFIG.csrfToken;
var SAVED_ANSWERS = window.ATTEMPT_CONFIG.savedAnswers;  // {qid: letra_visible}
var OPTION_MAP = window.ATTEMPT_CONFIG.optionMap;      // {qid: {visible: real}}
var autosaveController = null;                        // AbortController for pending autosave
var submitting = false;                               // Disallow new autosaves after submit

// Aplicar shuffling de textos de opciones según OPTION_MAP
document.addEventListener('DOMContentLoaded', function() {

  // Paso 1: Shufflear textos e imágenes de opciones según option_map
  Object.keys(OPTION_MAP).forEach(function(qid) {
    var mapping = OPTION_MAP[qid]; // {visible: real}
    // Obtener textos reales del DOM (A=option_a, B=option_b, etc. en orden original)
    var realTexts = {
      'A': document.getElementById('opttext_' + qid + '_A') ? document.getElementById('opttext_' + qid + '_A').textContent : '',
      'B': document.getElementById('opttext_' + qid + '_B') ? document.getElementById('opttext_' + qid + '_B').textContent : '',
      'C': document.getElementById('opttext_' + qid + '_C') ? document.getElementById('opttext_' + qid + '_C').textContent : '',
      'D': document.getElementById('opttext_' + qid + '_D') ? document.getElementById('opttext_' + qid + '_D').textContent : '',
    };
    var realImages = {
      'A': document.getElementById('optimg_' + qid + '_A') ? document.getElementById('optimg_' + qid + '_A').dataset.realUrl : '',
      'B': document.getElementById('optimg_' + qid + '_B') ? document.getElementById('optimg_' + qid + '_B').dataset.realUrl : '',
      'C': document.getElementById('optimg_' + qid + '_C') ? document.getElementById('optimg_' + qid + '_C').dataset.realUrl : '',
      'D': document.getElementById('optimg_' + qid + '_D') ? document.getElementById('optimg_' + qid + '_D').dataset.realUrl : '',
    };
    // Asignar texto e imagen real correspondiente a cada posición visible
    ['A','B','C','D'].forEach(function(visibleLetter) {
      var realLetter = mapping[visibleLetter];
      var textEl = document.getElementById('opttext_' + qid + '_' + visibleLetter);
      if (textEl && realTexts[realLetter] !== undefined) {
        textEl.textContent = realTexts[realLetter];
      }
      var imgEl = document.getElementById('optimg_' + qid + '_' + visibleLetter);
      var url = realImages[realLetter];
      if (imgEl && url) {
        imgEl.src = url;
        imgEl.style.display = 'inline-block';
      } else if (imgEl) {
        imgEl.style.display = 'none';
      }
    });
  });

  // Paso 2: Pre-seleccionar respuestas guardadas (letra visible)
  Object.keys(SAVED_ANSWERS).forEach(function(qid) {
    var visibleLetter = SAVED_ANSWERS[qid];
    if (!visibleLetter) return;
    var radio = document.querySelector(
      'input[name="question_' + qid + '"][value="' + visibleLetter + '"]'
    );
    if (radio) radio.checked = true;
  });

  updateProgress();
});

function updateProgress() {
  var answered = new Set(
    Array.from(document.querySelectorAll('.option-radio:checked')).map(function(r){ return r.dataset.qid; })
  );
  var count = answered.size;
  progressFill.style.width = (total > 0 ? (count / total) * 100 : 0) + '%';
  progressText.textContent = count + ' de ' + total + ' respondidas';
  document.querySelectorAll('.question-card').forEach(function(card) {
    card.classList.toggle('answered', answered.has(card.id.replace('qcard-', '')));
  });
}

function saveAnswer(questionId, visibleLetter) {
  if (submitting) return;  // already submitting final — ignore stale autosaves
  // Abort any pending autosave to avoid race with final submit
  if (autosaveController) autosaveController.abort();
  autosaveController = new AbortController();
  // Enviamos letra VISIBLE — el backend convierte a real usando option_map
  fetch(SAVE_URL, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'X-CSRFToken': CSRF_TOKEN,
    },
    body: JSON.stringify({
      question_id: parseInt(questionId),
      selected_option: visibleLetter,
    }),
    signal: autosaveController.signal,
  }).catch(function(err) {
    if (err.name !== 'AbortError') {
      console.warn('Auto-save failed:', err);
    }
  });
}

document.querySelectorAll('.option-radio').forEach(function(r) {
  r.addEventListener('change', function() {
    updateProgress();
    saveAnswer(r.dataset.qid, r.value);
  });
});

// Abort any pending autosave and block new ones once the student clicks submit
document.getElementById('quiz-form').addEventListener('submit', function(e) {
  if (autosaveController) autosaveController.abort();
  autosaveController = null;
  submitting = true;
});
