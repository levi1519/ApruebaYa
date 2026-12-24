(function() {
  var inputs = document.querySelectorAll('.otp-input');
  var hidden = document.getElementById('code-hidden');
  var btn    = document.getElementById('submit-btn');

  function syncHidden() {
    var val = '';
    inputs.forEach(function(inp) {
      val += inp.value;
      inp.style.borderColor = inp.value ? 'var(--ay-accent)' : 'var(--ay-border)';
    });
    hidden.value = val;
    btn.disabled = val.length < 6;
  }

  inputs.forEach(function(inp, idx) {
    inp.addEventListener('input', function() {
      this.value = this.value.replace(/\D/g,'').slice(-1);
      syncHidden();
      if (this.value && idx < inputs.length - 1) inputs[idx+1].focus();
    });
    inp.addEventListener('keydown', function(e) {
      if (e.key === 'Backspace' && !this.value && idx > 0) {
        inputs[idx-1].focus();
        inputs[idx-1].value = '';
        syncHidden();
      }
    });
    inp.addEventListener('paste', function(e) {
      e.preventDefault();
      var pasted = (e.clipboardData || window.clipboardData)
        .getData('text').replace(/\D/g,'').slice(0,6);
      pasted.split('').forEach(function(ch, i) {
        if (inputs[i]) inputs[i].value = ch;
      });
      var next = Math.min(pasted.length, inputs.length - 1);
      inputs[next].focus();
      syncHidden();
    });
  });

  if (inputs[0]) inputs[0].focus();
})();
