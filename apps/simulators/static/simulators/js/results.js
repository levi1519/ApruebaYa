window.addEventListener('load', function() {
  document.querySelectorAll('.topic-bar-fill').forEach(function(bar) {
    var target = bar.style.width;
    bar.style.width = '0%';
    setTimeout(function(){ bar.style.width = target; }, 200);
  });
});

function toggleResult(n) {
  var body = document.getElementById('rbody-' + n);
  var row  = document.getElementById('rrow-'  + n);
  var isOpen = body.classList.contains('open');
  body.classList.toggle('open', !isOpen);
  row.classList.toggle('open',  !isOpen);
}

function toggleSection(name) {
  var body = document.getElementById('sbody-' + name);
  var head = document.getElementById('shead-' + name);
  var isOpen = body.classList.contains('open');
  body.classList.toggle('open', !isOpen);
  head.classList.toggle('open', !isOpen);
}
