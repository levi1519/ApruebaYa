function syncCount(fieldId, countId) {
  var field = document.getElementById(fieldId);
  var counter = document.getElementById(countId);
  if (!field || !counter) return;
  function update() { counter.textContent = field.value.length; }
  field.addEventListener('input', update);
  update();
}
syncCount('bio-field',        'bio-count');
syncCount('experience-field', 'experience-count');
syncCount('education-field',  'education-count');
syncCount('teaching-field',   'teaching-count');
