// Shows the discount while typing, and a preview of the chosen photo.
(() => {
  const originalPrice = document.getElementById('original-price');
  const rescuePrice = document.getElementById('rescue-price');
  const hint = document.getElementById('discount-hint');

  function showDiscount() {
    const from = Number(originalPrice.value);
    const to = Number(rescuePrice.value);
    if (!from || !to) hint.textContent = '';
    else if (to >= from) hint.textContent = 'The rescue price must be lower than the normal price';
    else hint.textContent = `${Math.round((1 - to / from) * 100)}% off the normal price`;
  }
  originalPrice.addEventListener('input', showDiscount);
  rescuePrice.addEventListener('input', showDiscount);
  showDiscount();

  document.getElementById('photo-input').addEventListener('change', (event) => {
    const [file] = event.target.files;
    if (!file) return;
    const preview = document.getElementById('photo-preview');
    preview.src = URL.createObjectURL(file);
    preview.hidden = false;
  });
})();
