// Ensure Bootstrap Collapse plugin handles show class correctly for default-expanded items
document.addEventListener('DOMContentLoaded', function() {
  document.querySelectorAll('.collapse.show').forEach(function(el) {
    var trigger = document.querySelector('[data-bs-target="#' + el.id + '"]');
    if (trigger) {
      trigger.setAttribute('aria-expanded', 'true');
    }
  });
});
