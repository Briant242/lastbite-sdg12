(function () {
  const btn = document.getElementById('pin-location-btn');
  const label = document.getElementById('pin-location-label');
  if (btn && label) {
    btn.addEventListener('click', () => {
      label.textContent = label.textContent === 'Pin My Location' ? 'Location Pinned' : 'Pin My Location';
    });
  }
  const select = document.getElementById('partner-food-category');
  if (select) {
    select.addEventListener('change', () => {
      select.dataset.hasValue = select.value !== '' ? 'true' : 'false';
    });
  }
})();
