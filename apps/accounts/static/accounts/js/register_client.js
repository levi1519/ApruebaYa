// Page config (field ids, province/city map, flags) is provided by the inline
// bridge script in register_client.html via window.REGISTER_CLIENT_CONFIG.
var studentTypeSelect = document.getElementById(window.REGISTER_CLIENT_CONFIG.studentTypeId);
var clientInstitutionSection = document.getElementById('client_institution_section');
var enrollmentSection = document.getElementById('enrollment_section');

var enrollmentAsterisk = document.getElementById('enrollment_asterisk');
var requireStudentDoc = window.REGISTER_CLIENT_CONFIG.requireStudentDoc;

function toggleStudentSections() {
  var val = studentTypeSelect ? studentTypeSelect.value : '';
  var isUni = val === 'universitario';
  clientInstitutionSection.style.display = isUni ? 'block' : 'none';
  enrollmentSection.style.display = isUni ? 'block' : 'none';
  if (enrollmentAsterisk) {
    enrollmentAsterisk.style.display = (isUni && requireStudentDoc) ? 'inline' : 'none';
  }
}
if (studentTypeSelect) {
  studentTypeSelect.addEventListener('change', toggleStudentSections);
  toggleStudentSections();
}

var clientSearch = document.getElementById('client_institution_search');
var clientResults = document.getElementById('client_institution_results');
var clientInstId = document.getElementById('id_institution_id');
var clientManual = document.getElementById('client_manual_section');

// Provincia → Ciudad cascading dropdown
var provinceCityMap = window.REGISTER_CLIENT_CONFIG.provinceCityMap;
var provinceSelect = document.getElementById(window.REGISTER_CLIENT_CONFIG.provinceFieldId);
var citySelect = document.getElementById(window.REGISTER_CLIENT_CONFIG.cityFieldId);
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

var clientSearch = document.getElementById('client_institution_search');
var clientResults = document.getElementById('client_institution_results');
var clientInstId = document.getElementById('id_institution_id');
var clientManual = document.getElementById('client_manual_section');

if (clientSearch) {
  clientSearch.addEventListener('input', function() {
    var q = this.value.trim();
    if (q.length < 2) { clientResults.innerHTML = ''; return; }
    fetch('/api/institutions/?q=' + encodeURIComponent(q))
      .then(function(r){ return r.json(); })
      .then(function(data){
        clientResults.innerHTML = '';
        if (data.results.length === 0) {
          clientManual.style.display = 'block';
        } else {
          clientManual.style.display = 'none';
          data.results.forEach(function(inst){
            var item = document.createElement('button');
            item.type = 'button';
            item.className = 'list-group-item list-group-item-action';
            item.style.background = 'var(--ay-surface)';
            item.style.color = 'var(--ay-text)';
            item.textContent = inst.name + ' - ' + inst.city;
            item.addEventListener('click', function(){
              clientSearch.value = inst.name;
              if (clientInstId) clientInstId.value = inst.id;
              clientResults.innerHTML = '';
            });
            clientResults.appendChild(item);
          });
        }
      });
  });
}
