// Show/hide password toggle. Loaded per-template (not in auth_base):
// the password-reset page carries its own copy inside its page script,
// and a base-level copy would double-bind the listeners there.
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
