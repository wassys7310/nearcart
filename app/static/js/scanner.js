// Camera scanner for QR codes and barcodes, used by Scan pickup, Products and
// Stock. The library is only downloaded when someone starts the camera.
const Scanner = (function () {
  let active = null, loading = null;

  function load() {
    loading = loading || new Promise((resolve, reject) => {
      const script = document.createElement("script");
      script.src = "https://unpkg.com/html5-qrcode@2.3.8/html5-qrcode.min.js";
      script.onload = resolve;
      script.onerror = () => { loading = null; reject(new Error("The scanner could not be downloaded.")); };
      document.head.appendChild(script);
    });
    return loading;
  }

  function stop() {
    const current = active;
    active = null;
    return current ? current.stop().catch(() => {}) : Promise.resolve();
  }

  // Calls onCode once with the decoded text, then switches the camera off.
  function start(boxId, onCode) {
    const box = document.getElementById(boxId);
    box.classList.remove("hidden");
    box.textContent = "Starting the camera…";
    return stop().then(load).then(() => {
      box.textContent = "";
      const scanner = new Html5Qrcode(boxId);
      active = scanner;
      return scanner.start({ facingMode: "environment" }, { fps: 10, qrbox: { width: 240, height: 180 } },
        (text) => { if (active === scanner) stop().then(() => { box.classList.add("hidden"); onCode(text); }); },
        () => {});
    }).catch(() => {
      active = null;
      box.textContent = "The camera is not available. Allow camera access, or type the code instead.";
    });
  }
  return { start, stop };
})();
