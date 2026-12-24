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

(function() {
    var POLL_INTERVAL = 10000;
    var container = document.getElementById('upcoming-sessions-container');
    var csrfToken = document.querySelector('[name=csrfmiddlewaretoken]')?.value || '';

    function renderUpcomingSessions(data) {
        if (!data || !data.sessions) return;
        var reloadNeeded = false;
        data.sessions.forEach(function(s) {
            var row = container.querySelector('tr[data-session-id="' + s.id + '"]');
            if (!row) {
                // Session confirmed after page load: full reload to render the new row
                reloadNeeded = true;
                return;
            }
            var meetingBtn = row.querySelector('.session-meeting-btn');
            if (meetingBtn) {
                if (s.meeting_url && s.can_join_meeting) {
                    meetingBtn.innerHTML = '<a href="/sessions/' + s.id + '/meeting/" class="btn btn-sm fw-semibold me-1" style="background:var(--ay-secondary);color:hsl(222,47%,6%);border:none;border-radius:var(--radius-sm);">Iniciar</a>';
                } else if (s.meeting_url) {
                    meetingBtn.innerHTML = '<span class="btn btn-sm fw-semibold me-1" style="background:var(--ay-surface-2);color:var(--ay-text-muted);border:1px solid var(--ay-border);cursor:not-allowed;opacity:.6;" title="Disponible desde 10 minutos antes hasta 2 horas despu\u00e9s del inicio">Iniciar</span>';
                } else {
                    meetingBtn.innerHTML = '';
                }
            }
            var actionsBtn = row.querySelector('.session-actions-btn');
            if (actionsBtn) {
                if (s.can_complete_now) {
                    actionsBtn.innerHTML = '<form method="post" action="' + s.complete_url + '" class="d-inline">' +
                        '<input type="hidden" name="csrfmiddlewaretoken" value="' + csrfToken + '">' +
                        '<button type="submit" class="btn btn-sm fw-semibold me-1" onclick="return confirm(\'\u00bfMarcar esta sesi\u00f3n como completada?\')" style="background:hsla(160,60%,50%,0.15);color:#43D9AD;border:1px solid #43D9AD;border-radius:var(--radius-sm);">\u2713 Completada</button></form>';
                } else if (s.complete_window_expired) {
                    actionsBtn.innerHTML = '<span class="btn btn-sm fw-semibold me-1" style="background:var(--ay-surface-2);color:var(--ay-text-muted);border:1px solid var(--ay-border);cursor:not-allowed;opacity:.6;">Plazo vencido</span>';
                } else if (!row.querySelector('[data-bs-target^="#rescheduleModal"]')) {
                    // Keep the server-rendered Reagendar button; only show "En curso" when it is absent
                    actionsBtn.innerHTML = '<span class="btn btn-sm fw-semibold me-1" style="background:var(--ay-surface-2);color:var(--ay-text-muted);border:1px solid var(--ay-border);cursor:not-allowed;opacity:.6;" title="La sesi\u00f3n est\u00e1 en curso o est\u00e1 a punto de comenzar">En curso</span>';
                }
            }
        });
        if (reloadNeeded) window.location.reload();
    }

    function pollSessions() {
        fetch('/accounts/api/sessions/tutor/upcoming/')
            .then(function(r) { return r.ok ? r.json() : null; })
            .then(function(data) { renderUpcomingSessions(data); })
            .catch(function() {});
    }

    pollSessions();
    setInterval(pollSessions, POLL_INTERVAL);
})();
