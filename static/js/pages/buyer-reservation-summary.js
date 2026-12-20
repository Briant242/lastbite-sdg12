(function () {
      const state = {
        croissant: { qty: 1, price: 18, kg: 0.45 },
        pandan: { qty: 1, price: 15, kg: 0.40 },
      };

      function updateUI() {
        const total = state.croissant.qty * state.croissant.price + state.pandan.qty * state.pandan.price;
        const kg = (state.croissant.qty * state.croissant.kg + state.pandan.qty * state.pandan.kg).toFixed(2);
        const qc = document.getElementById('qty-croissant');
        const qp = document.getElementById('qty-pandan');
        const sw = document.getElementById('summary-waste');
        const st = document.getElementById('summary-total');
        const cl = document.getElementById('cta-label');
        if (qc) qc.textContent = String(state.croissant.qty);
        if (qp) qp.textContent = String(state.pandan.qty);
        if (sw) sw.textContent = '+' + kg + ' kg';
        if (st) st.textContent = total + 'k';
        if (cl) cl.textContent = 'Generate QR Pass — ' + total + 'k';
      }

      document.querySelectorAll('button[data-item]').forEach((btn) => {
        btn.addEventListener('click', () => {
          const item = btn.getAttribute('data-item');
          const action = btn.getAttribute('data-action');
          if (!state[item]) return;
          if (action === 'plus' && state[item].qty < 5) {
            state[item].qty += 1;
          } else if (action === 'minus' && state[item].qty > 1) {
            state[item].qty -= 1;
          }
          updateUI();
        });
      });
    })();
