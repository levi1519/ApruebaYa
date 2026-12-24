(function() {
  var btnChange = document.getElementById('btn-change-account');
  var accountForm = document.getElementById('payout-account-form');
  if (btnChange && accountForm) {
    btnChange.addEventListener('click', function() {
      accountForm.style.display = 'block';
      btnChange.style.display = 'none';
    });
  }
})();

(function() {
  var accountInput = document.querySelector('input[name="payout_account_number"]');
  if (accountInput) {
    accountInput.addEventListener('input', function(e) {
      e.target.value = e.target.value.replace(/\D/g, '');
    });
  }
})();
