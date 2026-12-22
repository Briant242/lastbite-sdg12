// Stock and visibility are saved without reloading the page.
(() => {
  const csrfToken = document.querySelector('meta[name="csrf-token"]').content;
  const errorBox = document.getElementById('dash-error');

  async function save(button, url, body = {}) {
    errorBox.hidden = true;
    setBusy(button, true);
    try {
      const response = await fetch(url, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken },
        body: JSON.stringify(body),
      });
      if (!response.ok) throw new Error(response.status);
      return await response.json();
    } catch (error) {
      errorBox.textContent = 'The change was not saved. Reload the page and try again.';
      errorBox.hidden = false;
      errorBox.scrollIntoView({ block: 'nearest' });
      return null;
    } finally {
      setBusy(button, false);
    }
  }

  document.querySelectorAll('.product-row').forEach((row) => {
    const url = `/vendor/products/${row.dataset.productId}`;

    row.querySelectorAll('[data-step]').forEach((button) => {
      button.addEventListener('click', async () => {
        const saved = await save(button, `${url}/stock`, { delta: Number(button.dataset.step) });
        if (saved) row.querySelector('.stepper-val').textContent = saved.stock_qty;
      });
    });

    const toggle = row.querySelector('.toggle-switch');
    toggle?.addEventListener('click', async () => {
      const saved = await save(toggle, `${url}/toggle`);
      if (saved) toggle.setAttribute('aria-checked', saved.is_active);
    });
  });
})();
