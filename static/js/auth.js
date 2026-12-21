// Interaksi form auth: lihat/sembunyikan password, validasi email & password secara langsung.
(function () {
  var EMAIL = /^[A-Za-z0-9](?:[A-Za-z0-9._%+-]{0,62}[A-Za-z0-9])?@(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,24}$/;

  document.querySelectorAll('[data-toggle-password]').forEach(function (btn) {
    btn.addEventListener('click', function () {
      var input = document.getElementById(btn.dataset.togglePassword);
      var show = input.type === 'password';
      input.type = show ? 'text' : 'password';
      btn.setAttribute('aria-label', show ? 'Sembunyikan password' : 'Tampilkan password');
    });
  });

  function setError(wrap, input, msg) {
    var box = wrap.querySelector('[data-error]'), hint = wrap.querySelector('[data-hint]');
    if (!box) return;
    box.textContent = msg || '';
    box.classList.toggle('hidden', !msg);
    input.classList.toggle('field-error', !!msg);
    if (hint) hint.classList.toggle('hidden', !!msg);
  }

  function check(input) {
    var v = input.value, kind = input.dataset.validate, wrap = input.closest('[data-field]');
    if (!wrap || !kind) return true;
    var msg = '';
    if (kind === 'email') {
      v = v.trim();
      if (v && !EMAIL.test(v)) msg = 'Format email belum benar. Contoh: nama@gmail.com atau nama@domain.com.';
    } else if (kind === 'password') {
      if (v && v.length < 8) msg = 'Password minimal 8 karakter.';
    } else if (kind.indexOf('match:') === 0) {
      var other = document.getElementById(kind.slice(6));
      if (v && other && v !== other.value) msg = 'Konfirmasi password tidak sama.';
    }
    setError(wrap, input, msg);
    return !msg;
  }

  document.querySelectorAll('[data-validate]').forEach(function (input) {
    input.addEventListener('blur', function () { check(input); });
    input.addEventListener('input', function () { if (input.classList.contains('field-error')) check(input); });
  });

  document.querySelectorAll('form').forEach(function (form) {
    form.addEventListener('submit', function (e) {
      var ok = true, first = null;
      form.querySelectorAll('[data-validate]').forEach(function (i) { if (!check(i)) { ok = false; first = first || i; } });
      if (!ok) { e.preventDefault(); first.focus(); }
    });
  });
})();
