(function() {
  var panel = document.getElementById('time-input-panel');
  var hiddenDate = document.getElementById('slot_date_hidden');
  var dateDisplay = document.getElementById('selected-date-display');
  var activeCell = null;

  document.querySelectorAll('.day-cell:not(.day-past)').forEach(function(cell) {
    cell.addEventListener('click', function() {
      var dateVal = this.dataset.date;
      if (!dateVal) return;

      // Deselect previous
      if (activeCell) {
        activeCell.classList.remove('day-selected');
      }

      // Toggle: if same cell clicked again, deselect
      if (activeCell === this) {
        activeCell = null;
        panel.classList.remove('visible');
        hiddenDate.value = '';
        return;
      }

      // Select this cell
      this.classList.add('day-selected');
      activeCell = this;
      hiddenDate.value = dateVal;

      // Format date for display
      var parts = dateVal.split('-');
      var d = new Date(parseInt(parts[0]), parseInt(parts[1]) - 1, parseInt(parts[2]));
      var dayNames = ['Domingo', 'Lunes', 'Martes', 'Miércoles', 'Jueves', 'Viernes', 'Sábado'];
      var monthNames = ['Enero', 'Febrero', 'Marzo', 'Abril', 'Mayo', 'Junio',
                        'Julio', 'Agosto', 'Septiembre', 'Octubre', 'Noviembre', 'Diciembre'];
      var formatted = dayNames[d.getDay()] + ' ' +
                      String(d.getDate()).padStart(2, '0') + '/' +
                      String(d.getMonth() + 1).padStart(2, '0') + '/' +
                      d.getFullYear();
      dateDisplay.textContent = '📅 ' + formatted;
      panel.classList.add('visible');
    });
  });

  // Keyboard support for Enter/Space
  document.querySelectorAll('.day-cell:not(.day-past)').forEach(function(cell) {
    cell.addEventListener('keydown', function(e) {
      if (e.key === 'Enter' || e.key === ' ') {
        e.preventDefault();
        this.click();
      }
    });
  });
})();
