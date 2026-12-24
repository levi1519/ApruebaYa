(function() {
  var p1       = document.getElementById('password1');
  var p2       = document.getElementById('password2');
  var bar      = document.getElementById('strength-bar');
  var barLabel = document.getElementById('strength-label');
  var matchMsg = document.getElementById('match-msg');
  var btn      = document.getElementById('submit-btn');
  var ruleLen  = document.getElementById('rule-len');
  var ruleNum  = document.getElementById('rule-num');

  var STRENGTH = [
    {label:'',          color:'transparent', pct:0},
    {label:'Muy débil', color:'#FF6584',     pct:20},
    {label:'Débil',     color:'#FF9B4E',     pct:40},
    {label:'Regular',   color:'#FFD166',     pct:60},
    {label:'Buena',     color:'#43D9AD',     pct:80},
    {label:'Excelente', color:'#43D9AD',     pct:100},
  ];

  document.querySelectorAll('.toggle-pw').forEach(function(t) {
    t.addEventListener('click', function() {
      var inp = document.getElementById(this.dataset.target);
      inp.type = inp.type === 'password' ? 'text' : 'password';
      var open = this.querySelector('.eye-open');
      var closed = this.querySelector('.eye-closed');
      if (inp.type === 'password') {
        open.style.display = 'none';
        closed.style.display = '';
      } else {
        open.style.display = '';
        closed.style.display = 'none';
      }
    });
  });

  function calcStrength(pw) {
    var s = 0;
    if (pw.length >= 8)  s++;
    if (pw.length >= 12) s++;
    if (/[A-Z]/.test(pw)) s++;
    if (/[0-9]/.test(pw)) s++;
    if (/[^A-Za-z0-9]/.test(pw)) s++;
    return s;
  }

  function updateUI() {
    var pw = p1.value, pw2 = p2.value;
    ruleLen.className = pw.length >= 8 ? 'ok' : '';
    ruleNum.className = !/^\d+$/.test(pw) && pw.length > 0 ? 'ok' : '';
    var s = STRENGTH[calcStrength(pw)];
    bar.style.width = s.pct + '%';
    bar.style.background = s.color;
    barLabel.textContent = pw.length > 0 ? s.label : '';
    barLabel.style.color = s.color;
    if (!pw2.length) {
      matchMsg.textContent = '';
    } else if (pw === pw2) {
      matchMsg.textContent = '✓ Las contraseñas coinciden';
      matchMsg.style.color = '#43D9AD';
    } else {
      matchMsg.textContent = '✗ Las contraseñas no coinciden';
      matchMsg.style.color = 'var(--ay-danger)';
    }
    btn.disabled = !(pw.length >= 8 && !/^\d+$/.test(pw) && pw === pw2 && pw2.length > 0);
  }

  p1.addEventListener('input', updateUI);
  p2.addEventListener('input', updateUI);
})();
