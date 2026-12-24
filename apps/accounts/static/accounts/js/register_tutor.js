// Page config (field ids, province/city map) is provided by the inline
// bridge script in register_tutor.html via window.REGISTER_TUTOR_CONFIG.
// Accumulating file list for the knowledge-document input (mirrors the
// session-request materials uploader): the native multiple input replaces
// its FileList on every selection, so files are merged into a DataTransfer
// and reassigned to the input before submit.
var selectedFiles = new DataTransfer();
var MAX_FILES = 5;

function handleFiles(newFiles) {
  for (var i = 0; i < newFiles.length; i++) {
    if (selectedFiles.files.length >= MAX_FILES) break;
    var exists = false;
    for (var j = 0; j < selectedFiles.files.length; j++) {
      if (selectedFiles.files[j].name === newFiles[i].name) { exists = true; break; }
    }
    if (!exists) selectedFiles.items.add(newFiles[i]);
  }
  document.getElementById('id_knowledge_document_file').files = selectedFiles.files;
  renderFileList();
}

function handleDrop(e) {
  e.preventDefault();
  document.getElementById('drop-zone').style.borderColor = 'var(--ay-border)';
  handleFiles(e.dataTransfer.files);
}

function removeFile(name) {
  var dt = new DataTransfer();
  for (var i = 0; i < selectedFiles.files.length; i++) {
    if (selectedFiles.files[i].name !== name) dt.items.add(selectedFiles.files[i]);
  }
  selectedFiles = dt;
  document.getElementById('id_knowledge_document_file').files = selectedFiles.files;
  renderFileList();
}

function renderFileList() {
  var container = document.getElementById('file-items');
  var listWrap  = document.getElementById('file-list');
  container.innerHTML = '';
  if (selectedFiles.files.length === 0) { listWrap.style.display = 'none'; return; }
  listWrap.style.display = 'block';
  for (var i = 0; i < selectedFiles.files.length; i++) {
    var f = selectedFiles.files[i];
    var sizeMB = (f.size / 1024 / 1024).toFixed(2);
    var item = document.createElement('div');
    item.style.cssText = 'display:flex;align-items:center;justify-content:space-between;' +
      'padding:10px 14px;margin-bottom:6px;border-radius:8px;' +
      'background:var(--ay-surface);border:1px solid var(--ay-border);';
    item.innerHTML =
      '<div style="display:flex;align-items:center;gap:10px;">' +
        '<span style="font-size:1.2rem;">📄</span>' +
        '<div>' +
          '<p style="margin:0;font-size:.88rem;font-weight:600;color:var(--ay-text);">' + f.name + '</p>' +
          '<p style="margin:0;font-size:.75rem;color:var(--ay-text-muted);">' + sizeMB + ' MB</p>' +
        '</div>' +
      '</div>' +
      '<button type="button" onclick="removeFile(\'' + f.name.replace(/'/g, "\\'") + '\')" ' +
        'style="background:none;border:none;color:var(--ay-danger);font-size:1.1rem;' +
        'cursor:pointer;padding:4px 8px;border-radius:6px;">✕</button>';
    container.appendChild(item);
  }
  if (selectedFiles.files.length >= MAX_FILES) {
    var warn = document.createElement('p');
    warn.style.cssText = 'font-size:.8rem;color:var(--ay-secondary);margin-top:6px;';
    warn.textContent = '✓ Límite de ' + MAX_FILES + ' archivos alcanzado.';
    container.appendChild(warn);
  }
}

  document.addEventListener('DOMContentLoaded', function() {
    var checkboxes = document.querySelectorAll('input[name="subjects_taught"]');
    var counter = document.getElementById('count');
    var MAX_SUBJECTS = 5;

    function updateCount() {
      var selected = document.querySelectorAll('input[name="subjects_taught"]:checked').length;
      counter.textContent = selected;
      var counterDiv = document.getElementById('subject-counter');
      if (selected >= 5) {
        counterDiv.style.color = '#ef4444';
        counterDiv.style.fontWeight = 'bold';
      } else {
        counterDiv.style.color = 'var(--ay-text-muted)';
        counterDiv.style.fontWeight = 'normal';
      }
    }

    checkboxes.forEach(function(checkbox) {
      checkbox.addEventListener('change', function() {
        var selected = document.querySelectorAll('input[name="subjects_taught"]:checked').length;
        if (selected > MAX_SUBJECTS) {
          this.checked = false;
          alert('Solo puedes seleccionar hasta 5 materias');
        }
        updateCount();
      });
    });

    // Make the whole subject card clickable. Clicks on the checkbox or label
    // toggle natively, so skip those to avoid a double-toggle; the dispatched
    // change event reuses the max-5-limit/counter logic above.
    document.querySelectorAll('.subject-card').forEach(function(card) {
      card.addEventListener('click', function(e) {
        if (e.target.closest('input, label')) return;
        var cb = card.querySelector('input[name="subjects_taught"]');
        cb.checked = !cb.checked;
        cb.dispatchEvent(new Event('change', { bubbles: true }));
      });
    });
    updateCount();

    var employmentSelect = document.getElementById(window.REGISTER_TUTOR_CONFIG.employmentStatusId);
    var institutionSection = document.getElementById('institution_section');
    var credentialSection = document.getElementById('institutional_credential_section');

    function toggleEmploymentSections() {
      var val = employmentSelect ? employmentSelect.value : '';
      if (val === 'docente_activo') {
        institutionSection.style.display = 'block';
        credentialSection.style.display = 'block';
      } else {
        institutionSection.style.display = 'none';
        credentialSection.style.display = 'none';
      }
    }
    if (employmentSelect) {
      employmentSelect.addEventListener('change', toggleEmploymentSections);
      toggleEmploymentSections();
    }

    var searchInput = document.getElementById('institution_search');
    var resultsDiv = document.getElementById('institution_results');
    var institutionIdInput = document.getElementById(window.REGISTER_TUTOR_CONFIG.institutionIdFieldId);
    var manualSection = document.getElementById('manual_institution_section');

    // Provincia → Ciudad cascading dropdown
    var provinceCityMap = window.REGISTER_TUTOR_CONFIG.provinceCityMap;
    var provinceSelect = document.getElementById(window.REGISTER_TUTOR_CONFIG.provinceFieldId);
    var citySelect = document.getElementById(window.REGISTER_TUTOR_CONFIG.cityFieldId);
    var manualCitySection = document.getElementById('manual_city_section');

    function filterCities() {
      var province = provinceSelect ? provinceSelect.value : '';
      var allowed = provinceCityMap[province] || [];
      for (var i = 0; i < citySelect.options.length; i++) {
        var opt = citySelect.options[i];
        if (opt.value === '' || opt.value === 'Otra') {
          opt.style.display = '';
        } else if (!province) {
          opt.style.display = 'none';
        } else {
          opt.style.display = allowed.indexOf(opt.value) !== -1 ? '' : 'none';
        }
      }
      if (citySelect.value && citySelect.value !== 'Otra' && allowed.indexOf(citySelect.value) === -1) {
        citySelect.value = '';
      }
      toggleManualCity();
    }

    function toggleManualCity() {
      if (citySelect && citySelect.value === 'Otra') {
        manualCitySection.style.display = 'block';
      } else {
        manualCitySection.style.display = 'none';
      }
    }

    if (provinceSelect && citySelect) {
      provinceSelect.addEventListener('change', filterCities);
      citySelect.addEventListener('change', toggleManualCity);
      filterCities();
    }

    var searchInput = document.getElementById('institution_search');
    var resultsDiv = document.getElementById('institution_results');
    var institutionIdInput = document.getElementById(window.REGISTER_TUTOR_CONFIG.institutionIdFieldId);
    var manualSection = document.getElementById('manual_institution_section');

    if (searchInput) {
      searchInput.addEventListener('input', function() {
        var q = this.value.trim();
        if (q.length < 2) { resultsDiv.innerHTML = ''; return; }
        fetch('/api/institutions/?q=' + encodeURIComponent(q))
          .then(function(r) { return r.json(); })
          .then(function(data) {
            resultsDiv.innerHTML = '';
            if (data.results.length === 0) {
              manualSection.style.display = 'block';
              resultsDiv.innerHTML = '<div class="list-group-item text-muted">No se encontraron resultados. Ingresa manualmente abajo.</div>';
            } else {
              manualSection.style.display = 'none';
              data.results.forEach(function(inst) {
                var item = document.createElement('button');
                item.type = 'button';
                item.className = 'list-group-item list-group-item-action';
                item.style.background = 'var(--ay-surface)';
                item.style.color = 'var(--ay-text)';
                item.textContent = inst.name + ' - ' + inst.city;
                item.addEventListener('click', function() {
                  searchInput.value = inst.name;
                  institutionIdInput.value = inst.id;
                  resultsDiv.innerHTML = '';
                });
                resultsDiv.appendChild(item);
              });
            }
          });
      });
    }
  });
