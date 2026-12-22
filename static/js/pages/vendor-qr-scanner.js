// Camera scanning, for browsers that can read QR codes themselves (mostly Chrome on Android).
// Elsewhere the camera area stays hidden and the vendor types the code.
(async () => {
  if (!('BarcodeDetector' in window) || !navigator.mediaDevices) return;
  const formats = await BarcodeDetector.getSupportedFormats().catch(() => []);
  if (!formats.includes('qr_code')) return;

  const button = document.getElementById('scan-start');
  const video = document.getElementById('scan-video');
  const note = document.getElementById('scan-note');
  document.getElementById('scan-area').hidden = false;

  button.addEventListener('click', async () => {
    setBusy(button, true);
    let stream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: 'environment' } });
      video.srcObject = stream;
      video.hidden = false;
      await video.play();
    } catch (error) {
      stream?.getTracks().forEach((track) => track.stop());
      video.hidden = true;
      note.textContent = 'The camera is not available. Allow camera access, or type the code below.';
      setBusy(button, false);
      return;
    }
    setBusy(button, false);
    button.hidden = true;
    note.textContent = "Point the camera at the buyer's QR code.";
    lookForCode(stream);
  });

  async function lookForCode(stream) {
    const detector = new BarcodeDetector({ formats: ['qr_code'] });
    // detect() fails while the camera is still starting. Just try the next frame.
    const [found] = await detector.detect(video).catch(() => []);
    const code = found ? found.rawValue.trim().toUpperCase() : '';
    if (/^[A-Z0-9-]{3,32}$/.test(code)) {
      stream.getTracks().forEach((track) => track.stop());
      location.search = `?code=${encodeURIComponent(code)}`;
    } else {
      setTimeout(lookForCode, 250, stream);
    }
  }
})();
