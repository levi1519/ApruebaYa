// Checklist en vivo de requisitos de contraseña.
// Se activa buscando un input con id "id_password1" y un contenedor
// "password_requirements" en el DOM (ambos ya vienen en los templates
// de registro). Si no existen, el script no hace nada.
(function () {
    var passwordInput = document.getElementById('id_password1');
    var checklist = document.getElementById('password_requirements');
    if (!passwordInput || !checklist) return;

    var rules = [
        { id: 'req_length', test: function (v) { return v.length >= 8; } },
        { id: 'req_lower', test: function (v) { return /[a-z]/.test(v); } },
        { id: 'req_upper', test: function (v) { return /[A-Z]/.test(v); } },
        { id: 'req_number', test: function (v) { return /[0-9]/.test(v); } },
        { id: 'req_symbol', test: function (v) { return /[^A-Za-z0-9]/.test(v); } }
    ];

    function updateChecklist() {
        var value = passwordInput.value || '';
        rules.forEach(function (rule) {
            var item = document.getElementById(rule.id);
            if (!item) return;
            var passed = rule.test(value);
            item.classList.toggle('req-ok', passed);
            item.classList.toggle('req-pending', !passed);
            var icon = item.querySelector('.req-icon');
            if (icon) icon.textContent = passed ? '✓' : '○';
        });
    }

    passwordInput.addEventListener('input', updateChecklist);
    passwordInput.addEventListener('focus', function () {
        checklist.style.display = 'block';
    });
    updateChecklist();
})();
