(function () {
  var stored = localStorage.getItem('ay-theme');
  var prefersDark = window.matchMedia('(prefers-color-scheme: dark)').matches;
  var theme = stored || (prefersDark ? 'dark' : 'light');
  document.documentElement.setAttribute('data-bs-theme', theme);

  window.toggleTheme = function () {
    var current = document.documentElement.getAttribute('data-bs-theme');
    var next = current === 'dark' ? 'light' : 'dark';
    document.documentElement.setAttribute('data-bs-theme', next);
    localStorage.setItem('ay-theme', next);
    var icon = document.getElementById('theme-icon');
    if (icon) icon.textContent = next === 'dark' ? '☀️' : '🌙';
  };

  window.toggleSidebar = function () {
    var sidebar = document.getElementById('ay-sidebar');
    // Below the lg breakpoint (same 991.98px as the CSS media query) the
    // sidebar is an off-canvas panel driven by .open; on desktop .collapsed
    // switches it to the 68px icon rail.
    if (window.matchMedia('(max-width: 991.98px)').matches) {
      sidebar.classList.toggle('open');
    } else {
      sidebar.classList.toggle('collapsed');
      document.getElementById('ay-main').classList.toggle('sidebar-collapsed');
    }
  };
})();
