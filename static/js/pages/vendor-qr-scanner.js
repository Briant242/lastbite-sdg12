// Scan QR lewat kamera memakai BarcodeDetector bawaan browser (Chrome/Edge/Android).
// Jika tidak didukung, tombol kamera disembunyikan dan vendor tetap bisa mengetik kode manual.
(function () {
  const btn = document.getElementById('scan-start');
  const video = document.getElementById('scan-video');
  if (!btn || !video || !('BarcodeDetector' in window) || !navigator.mediaDevices) return;
  btn.classList.remove('hidden');

  let stream = null;
  btn.addEventListener('click', async () => {
    try {
      stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: 'environment' } });
    } catch (e) {
      btn.textContent = 'Kamera tidak diizinkan';
      return;
    }
    const detector = new BarcodeDetector({ formats: ['qr_code'] });
    video.srcObject = stream;
    video.classList.remove('hidden');
    await video.play();
    btn.classList.add('hidden');

    const tick = async () => {
      if (!stream) return;
      try {
        const codes = await detector.detect(video);
        if (codes.length) {
          const code = String(codes[0].rawValue || '').trim().toUpperCase();
          if (/^[A-Z0-9-]{3,32}$/.test(code)) {
            stream.getTracks().forEach((t) => t.stop());
            stream = null;
            window.location.href = '?code=' + encodeURIComponent(code);
            return;
          }
        }
      } catch (e) { /* frame belum siap, coba lagi */ }
      setTimeout(tick, 250);
    };
    tick();
  });
})();
