(function () {
      let qty = 1;
      const maxQty = 3;
      const unitSale = 18;
      const unitOrig = 40;
      const minusBtn = document.getElementById('qty-minus');
      const plusBtn = document.getElementById('qty-plus');
      const qtyEl = document.getElementById('qty-value');
      const priceEl = document.getElementById('editorial-price');
      const strikeEl = document.getElementById('editorial-strike');

      function render() {
        if (qtyEl) qtyEl.textContent = String(qty);
        if (priceEl) priceEl.textContent = (qty * unitSale) + 'k';
        if (strikeEl) strikeEl.textContent = (qty * unitOrig) + 'k';
      }

      if (minusBtn) {
        minusBtn.addEventListener('click', () => {
          if (qty > 1) {
            qty -= 1;
            render();
          }
        });
      }
      if (plusBtn) {
        plusBtn.addEventListener('click', () => {
          if (qty < maxQty) {
            qty += 1;
            render();
          }
        });
      }
    })();
