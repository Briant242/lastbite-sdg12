(function () {
  document.querySelectorAll('.product-row').forEach((row) => {
    const minusBtn = row.querySelector('.stepper-minus');
    const plusBtn = row.querySelector('.stepper-plus');
    const valEl = row.querySelector('.stepper-val');
    const toggleBtn = row.querySelector('.toggle-switch');

    if (minusBtn && valEl) {
      minusBtn.addEventListener('click', () => {
        const current = parseInt(valEl.textContent || '0', 10);
        if (current > 0) valEl.textContent = String(current - 1);
      });
    }
    if (plusBtn && valEl) {
      plusBtn.addEventListener('click', () => {
        const current = parseInt(valEl.textContent || '0', 10);
        valEl.textContent = String(current + 1);
      });
    }
    if (toggleBtn) {
      toggleBtn.addEventListener('click', () => {
        const isChecked = toggleBtn.getAttribute('aria-checked') === 'true';
        toggleBtn.setAttribute('aria-checked', String(!isChecked));
      });
    }
  });
})();
