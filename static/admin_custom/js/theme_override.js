/* ApruebaYA Admin — Theme toggle override: cycle only light ↔ auto */
(function () {
  'use strict';

  function applyTheme(mode) {
    document.documentElement.dataset.theme = mode;
    localStorage.setItem('theme', mode);
  }

  function correctStoredTheme() {
    var stored = localStorage.getItem('theme');
    if (stored === 'dark') {
      applyTheme('auto');
    }
  }

  function cycleTheme() {
    var current = localStorage.getItem('theme') || 'auto';
    var next = (current === 'light') ? 'auto' : 'light';
    applyTheme(next);
  }

  function patchToggleButtons() {
    var buttons = document.getElementsByClassName('theme-toggle');
    Array.from(buttons).forEach(function (btn) {
      // Strip Django's anonymous listener by replacing the node
      var clone = btn.cloneNode(true);
      btn.parentNode.replaceChild(clone, btn);
      // Attach our own listener
      clone.addEventListener('click', cycleTheme);
    });
  }

  // Correct any pre-existing "dark" value on load
  correctStoredTheme();

  // Patch buttons after Django's theme.js has run (it hooks on 'load')
  if (document.readyState === 'complete') {
    patchToggleButtons();
  } else {
    window.addEventListener('load', patchToggleButtons);
  }
})();
