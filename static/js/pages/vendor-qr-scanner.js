// Camera scanning with the browser's BarcodeDetector (Chrome, Edge, Android).
// The camera area only appears when it can work; typing the code always works.
(function () {
  const area = document.getElementById('scan-area');
  const btn = document.getElementById('scan-start');
  const video = document.getElementById('scan-video');
  const note = document.getElementById('scan-note');
  if (!area || !('BarcodeDetector' in window) || !navigator.mediaDevices) return;
  area.hidden = false;

  let stream = null;
  btn.addEventListener('click', async () => {
    window.lbBusy(btn, true);
    try {
      stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: 'environment' } });
    } catch (e) {
      window.lbBusy(btn, false);
      note.textContent = 'The camera is not available. Allow camera access, or type the code below.';
      return;
    }
    window.lbBusy(btn, false);
    const detector = new BarcodeDetector({ formats: ['qr_code'] });
    video.srcObject = stream;
    video.hidden = false;
    await video.play();
    btn.hidden = true;
    note.textContent = 'Point the camera at the buyer\'s QR code.';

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
      } catch (e) { /* frame not ready yet */ }
      setTimeout(tick, 250);
    };
    tick();
  });
})();
