// Theme bootstrap for the standalone error pages. Loaded synchronously in
// <head> (before the stylesheets) so the theme applies without a flash.
(function () {
  var t = localStorage.getItem('ay-theme');
  var d = window.matchMedia('(prefers-color-scheme: dark)').matches;
  document.documentElement.setAttribute('data-bs-theme', t || (d ? 'dark' : 'light'));
})();
