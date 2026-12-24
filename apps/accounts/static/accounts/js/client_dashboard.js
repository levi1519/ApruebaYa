(function() {
    const POLL_INTERVAL = 5000;
    const AUTO_DISMISS  = 10000;
    const container = document.getElementById('notifications-container');
    const csrfToken = document.querySelector('[name=csrfmiddlewaretoken]')?.value || '';
    const seen = new Set();

    function renderNotification(notif) {
        if (seen.has(notif.id)) return;
        seen.add(notif.id);

        const div = document.createElement('div');
        div.className = 'alert alert-dismissible fade show d-flex justify-content-between align-items-center mb-3';
        div.style.cssText = 'background:hsla(48,96%,53%,0.08);border:1px solid var(--ay-secondary);border-radius:var(--radius);';
        div.setAttribute('role', 'alert');
        div.innerHTML = `
            <span style="color:var(--ay-text);">🔔 ${notif.message}</span>
            <button type="button" class="btn-close ms-3" aria-label="Cerrar"></button>
        `;

        div.querySelector('.btn-close').addEventListener('click', () => {
            markRead(notif.id, div);
        });

        container.prepend(div);

        setTimeout(() => markRead(notif.id, div), AUTO_DISMISS);
    }

    function markRead(notifId, div) {
        if (!div.isConnected) return;
        fetch('/notifications/read/' + notifId + '/', {
            method: 'POST',
            headers: {
                'X-CSRFToken': csrfToken,
                'X-Requested-With': 'XMLHttpRequest',
            },
        }).then(function (r) {
            // Only clear it from view once the server confirms it was marked read;
            // on any failure leave it visible so a genuine retry is possible.
            if (!r.ok) return;
            div.classList.remove('show');
            setTimeout(function () { div.remove(); }, 300);
        }).catch(function () {});
    }

    function poll() {
        fetch('/accounts/api/notifications/unread/')
            .then(r => r.ok ? r.json() : null)
            .then(data => {
                if (data?.notifications) {
                    data.notifications.forEach(renderNotification);
                }
            })
            .catch(() => {});
    }

    poll();
    setInterval(poll, POLL_INTERVAL);
})();

document.querySelectorAll('.star-selector').forEach(function(selector) {
  var stars = selector.querySelectorAll('.star');
  var form = selector.closest('form');
  var hiddenInput = form.querySelector('.rating-input');
  var commentInput = form.querySelector('input[name="comment"]');

  function paintStars(value) {
    stars.forEach(function(star) {
      var starValue = parseInt(star.dataset.value, 10);
      star.style.color = starValue <= value ? 'var(--ay-secondary)' : 'var(--ay-text-muted)';
    });
  }

  stars.forEach(function(star) {
    star.addEventListener('mouseenter', function() {
      paintStars(parseInt(star.dataset.value, 10));
    });
    star.addEventListener('click', function() {
      var value = parseInt(star.dataset.value, 10);
      hiddenInput.value = value;
      paintStars(value);
      // Reveal the optional comment field once a rating is chosen
      commentInput.style.display = '';
    });
  });

  selector.addEventListener('mouseleave', function() {
    var currentValue = parseInt(hiddenInput.value, 10) || 0;
    paintStars(currentValue);
  });
});

(function() {
    var POLL_INTERVAL = 10000;
    var container = document.getElementById('resources-widget-container');

    function renderResources(data) {
        if (!data || !data.sessions) return;
        if (data.sessions.length === 0) {
            container.innerHTML = '<p class="mb-0" style="color:var(--ay-text-muted);">No tienes sesiones completadas a\u00fan.</p>';
            return;
        }
        var html = '<div class="d-flex flex-column gap-2">';
        data.sessions.forEach(function(s) {
            var checklist = '';
            if (!s.has_video || !s.has_resource || !s.has_pdf || !s.resources_sent || !s.sim_approved) {
                checklist = '<div style="font-size:0.8rem;color:var(--ay-text-muted);margin-top:4px;">' +
                    '\ud83d\udcf9 Video ' + (s.has_video ? '\u2705' : '\u2717') +
                    ' \u00b7 \ud83d\udcc4 PDF ' + (s.has_pdf ? '\u2705' : '\u2717') +
                    ' \u00b7 \ud83d\udd17 Recurso ' + (s.has_resource ? '\u2705' : '\u2717') +
                    '</div>';
            }
            var actionHtml = '';
            if (s.has_video && s.has_resource && s.has_pdf && s.resources_sent && s.sim_approved) {
                actionHtml = '<a href="/simulators/' + s.sim_pk + '/" class="btn btn-sm fw-semibold" style="background:var(--ay-primary);color:#fff;border:none;border-radius:var(--radius-sm);">\ud83d\ude80 Hacer simulacro</a>';
            } else if (s.sim_approved === false && s.sim_pk) {
                actionHtml = '<span style="font-size:0.8rem;color:var(--ay-secondary);">\u23f3 En revisi\u00f3n</span>';
            } else {
                actionHtml = '<span style="font-size:0.8rem;color:var(--ay-text-muted);">\u23f3 Pendiente de tutor</span>';
            }
            html += '<div class="d-flex align-items-center justify-content-between p-3 rounded-3" style="background:var(--ay-surface-2);border:1px solid var(--ay-border);">' +
                '<div><span class="fw-semibold">' + s.subject + '</span>' +
                '<span style="color:var(--ay-text-muted);font-size:0.85rem;"> \u2014 ' + s.tutor_name + '</span><br>' +
                '<small style="color:var(--ay-text-muted);">' + s.scheduled_date + ' · ' + s.time_range + '</small>' +
                checklist + '</div>' +
                '<div>' + actionHtml + '</div></div>';
        });
        html += '</div>';
        container.innerHTML = html;
    }

    function pollResources() {
        fetch('/accounts/api/sessions/client/resources/')
            .then(function(r) { return r.ok ? r.json() : null; })
            .then(function(data) { renderResources(data); })
            .catch(function() {});
    }

    pollResources();
    setInterval(pollResources, POLL_INTERVAL);
})();

(function() {
    var POLL_INTERVAL = 10000;
    var container = document.getElementById('client-upcoming-sessions-container');

    function escapeHtml(text) {
        var div = document.createElement('div');
        div.textContent = text;
        return div.innerHTML;
    }

    // Moves a session that crossed the 2h-past-start mark from the upcoming
    // table into the history card grid, mirroring the server-rendered shell.
    // Rating/report/resource data is not in this payload, so the card links
    // to a reload for full detail.
    function transitionToHistory(s) {
        var row = container.querySelector('tr[data-session-id="' + s.id + '"]');
        if (!row) return;
        var grid = document.getElementById('historial-card-grid');
        if (!grid) {
            // History section renders empty-state markup with no grid; a full
            // reload lets the server rebuild both sections consistently.
            window.location.reload();
            return;
        }
        row.remove();
        var col = document.createElement('div');
        col.className = 'col-md-6';
        col.innerHTML =
            '<div class="p-3 rounded-3 h-100" style="background:var(--ay-surface-2);border:1px solid var(--ay-border);">' +
              '<div class="d-flex justify-content-between align-items-start mb-2">' +
                '<div>' +
                  '<h6 class="fw-bold mb-1" style="font-size:0.95rem;">' + escapeHtml(s.subject) + '</h6>' +
                  '<p class="mb-1" style="font-size:0.8rem;color:var(--ay-text-muted);">Tutor: ' + escapeHtml(s.tutor_name) + '</p>' +
                  '<p class="mb-0" style="font-size:0.78rem;color:var(--ay-text-muted);">' + s.scheduled_date + ' · ' + s.time_range + '</p>' +
                '</div>' +
                '<span class="badge rounded-pill px-3" style="background:hsla(160,60%,50%,0.15);color:#43D9AD;border:1px solid #43D9AD;">Completada</span>' +
              '</div>' +
              '<p class="mt-2 mb-0" style="font-size:0.78rem;color:var(--ay-text-muted);">' +
                '<a href="" style="color:var(--ay-primary);">Recarga la página</a> para calificar o reportar esta clase.' +
              '</p>' +
            '</div>';
        grid.prepend(col);
    }

    function updateJoinButtons(data) {
        if (!data || !data.sessions) return;
        data.sessions.forEach(function(s) {
            if (s.ended) {
                transitionToHistory(s);
                return;
            }
            var row = container.querySelector('tr[data-session-id="' + s.id + '"]');
            if (!row) return;
            var btnContainer = row.querySelector('.join-meeting-btn');
            if (!btnContainer) return;
            if (s.meeting_url && s.can_join_meeting) {
                btnContainer.innerHTML = '<a href="/sessions/' + s.id + '/meeting/" class="btn btn-sm fw-semibold" style="background:var(--ay-primary);color:#fff;border:none;border-radius:var(--radius-sm);">Entrar</a>';
            } else if (s.meeting_url) {
                btnContainer.innerHTML = '<span class="btn btn-sm fw-semibold" style="background:var(--ay-surface-2);color:var(--ay-text-muted);border:1px solid var(--ay-border);cursor:not-allowed;opacity:.6;" title="Disponible desde 10 minutos antes hasta 2 horas despu\u00e9s del inicio">Entrar</span>';
            } else {
                btnContainer.innerHTML = '<span style="font-size:0.8rem;color:var(--ay-text-muted);">Pendiente enlace</span>';
            }
        });
    }

    function pollUpcoming() {
        fetch('/accounts/api/sessions/client/upcoming/')
            .then(function(r) { return r.ok ? r.json() : null; })
            .then(function(data) { updateJoinButtons(data); })
            .catch(function() {});
    }

    pollUpcoming();
    setInterval(pollUpcoming, POLL_INTERVAL);
})();
