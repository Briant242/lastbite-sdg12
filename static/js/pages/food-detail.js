// Quantity buttons. The price follows the quantity.
(() => {
  const picker = document.getElementById('quantity');
  if (!picker) return;
  const max = Number(picker.dataset.max);
  const price = Number(picker.dataset.price);
  const originalPrice = Number(picker.dataset.originalPrice);
  const input = picker.querySelector('input');
  const rupiah = (amount) => `Rp ${amount.toLocaleString('en-US')}`;

  function change(step) {
    const quantity = Math.min(max, Math.max(1, Number(input.value) + step));
    input.value = quantity;
    picker.querySelector('output').textContent = quantity;
    document.getElementById('price').textContent = rupiah(quantity * price);
    document.getElementById('price-strike').textContent = rupiah(quantity * originalPrice);
  }

  picker.querySelectorAll('[data-step]').forEach((button) => {
    button.addEventListener('click', () => change(Number(button.dataset.step)));
  });
})();
