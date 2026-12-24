// Data (province/city map, area/subject map, active filters) comes from the
// inline bridge script in tutor_selection.html via window.TUTOR_SELECTION_CONFIG.
var provinceCities = window.TUTOR_SELECTION_CONFIG.provinceCities;
var areaSubs = window.TUTOR_SELECTION_CONFIG.areaSubjects;

var provinceSelect = document.getElementById('province-select');
var citySelect     = document.getElementById('city-select');
var areaSelect     = document.getElementById('area-select');
var subjectSelect  = document.getElementById('subject-select');

function updateCities() {
  var province = provinceSelect.value;
  citySelect.innerHTML = '<option value="">Todas las ciudades</option>';
  if (province && provinceCities[province]) {
    provinceCities[province].forEach(function(city) {
      var opt = document.createElement('option');
      opt.value = city;
      opt.textContent = city;
      citySelect.appendChild(opt);
    });
  }
}

function updateSubjects() {
  var area = areaSelect.value;
  subjectSelect.innerHTML = '<option value="">Todas las materias</option>';
  if (area && areaSubs[area]) {
    areaSubs[area].forEach(function(sub) {
      var opt = document.createElement('option');
      opt.value = sub;
      opt.textContent = sub;
      subjectSelect.appendChild(opt);
    });
  }
}

provinceSelect.addEventListener('change', function() {
  updateCities();
  citySelect.value = '';
});

areaSelect.addEventListener('change', updateSubjects);

if (provinceSelect.value) { updateCities(); }
if (window.TUTOR_SELECTION_CONFIG.cityFilter && citySelect) { citySelect.value = window.TUTOR_SELECTION_CONFIG.cityFilter; }
if (areaSelect.value) {
  updateSubjects();
  if (window.TUTOR_SELECTION_CONFIG.subjectFilter) { subjectSelect.value = window.TUTOR_SELECTION_CONFIG.subjectFilter; }
}
