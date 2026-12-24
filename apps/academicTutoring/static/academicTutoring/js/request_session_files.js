var selectedFiles = new DataTransfer();

function handleFiles(newFiles) {
  if (newFiles.length === 0) return;
  // Single-file input: a new selection replaces the previous one
  var dt = new DataTransfer();
  dt.items.add(newFiles[0]);
  selectedFiles = dt;
  document.getElementById('material-input').files = selectedFiles.files;
  renderFileList();
}

function handleDrop(e) {
  e.preventDefault();
  document.getElementById('drop-zone').style.borderColor = 'var(--ay-border)';
  handleFiles(e.dataTransfer.files);
}

function removeFile(name) {
  var dt = new DataTransfer();
  for (var i = 0; i < selectedFiles.files.length; i++) {
    if (selectedFiles.files[i].name !== name) dt.items.add(selectedFiles.files[i]);
  }
  selectedFiles = dt;
  document.getElementById('material-input').files = selectedFiles.files;
  renderFileList();
}

function renderFileList() {
  var container = document.getElementById('file-items');
  var listWrap  = document.getElementById('file-list');
  container.innerHTML = '';
  if (selectedFiles.files.length === 0) { listWrap.style.display = 'none'; return; }
  listWrap.style.display = 'block';
  for (var i = 0; i < selectedFiles.files.length; i++) {
    var f = selectedFiles.files[i];
    var sizeMB = (f.size / 1024 / 1024).toFixed(2);
    var item = document.createElement('div');
    item.style.cssText = 'display:flex;align-items:center;justify-content:space-between;' +
      'padding:10px 14px;margin-bottom:6px;border-radius:8px;' +
      'background:var(--ay-surface);border:1px solid var(--ay-border);';
    item.innerHTML =
      '<div style="display:flex;align-items:center;gap:10px;">' +
        '<span style="font-size:1.2rem;">📄</span>' +
        '<div>' +
          '<p style="margin:0;font-size:.88rem;font-weight:600;color:var(--ay-text);">' + f.name + '</p>' +
          '<p style="margin:0;font-size:.75rem;color:var(--ay-text-muted);">' + sizeMB + ' MB</p>' +
        '</div>' +
      '</div>' +
      '<button type="button" onclick="removeFile(\'' + f.name.replace(/'/g, "\\'") + '\')" ' +
        'style="background:none;border:none;color:var(--ay-danger);font-size:1.1rem;' +
        'cursor:pointer;padding:4px 8px;border-radius:6px;">✕</button>';
    container.appendChild(item);
  }
}
