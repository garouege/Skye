// Temaya uygun başlık çubuğu: Windows'un kendi başlık çubuğu yok (skye_webui.py, frameless).
// Taşıma, boyutlandırma, küçültme, büyütme ve kapatma Skye penceresinin Python tarafındaki WindowApi ile yapılır.
// Normal bir tarayıcıda açılırsa (pywebview yoksa) başlık çubuğu hiç görünmez.
(function () {
  const bar = document.getElementById("titlebar");
  const api = () => window.pywebview && window.pywebview.api;
  let lastDown = 0;

  const setMax = m => document.body.classList.toggle("maxed", !!m);

  function ready() {
    if (!api() || document.body.classList.contains("frameless")) return;
    document.body.classList.add("frameless");
    api().is_max().then(setMax);
  }
  window.addEventListener("pywebviewready", ready);
  ready();

  bar.addEventListener("mousedown", e => {
    if (e.button !== 0 || e.target.closest(".tb-btn") || !api()) return;
    const now = Date.now();
    if (now - lastDown < 380) {                // çift tıklama: büyüt / eski hâline dön
      lastDown = 0;
      api().toggle_max().then(setMax);
      return;
    }
    lastDown = now;
    e.preventDefault();
    grabbing = true;
    api().drag().then(setMax);
  });

  bar.querySelectorAll(".tb-btn").forEach(b => b.addEventListener("click", () => {
    if (!api()) return;
    const act = b.dataset.act;
    if (act === "min") api().minimize();
    else if (act === "max") api().toggle_max().then(setMax);
    else if (act === "close") api().close();
  }));

  document.querySelectorAll(".edge").forEach(d => d.addEventListener("mousedown", e => {
    if (e.button === 0 && api()) { e.preventDefault(); grabbing = true; api().resize(d.dataset.edge); }
  }));

  // taşırken/boyutlandırırken: fare her kıpırdadığında pencere yeni yere (aynı anda tek istek)
  let grabbing = false, inFlight = false, again = false;
  function track() {
    if (inFlight) { again = true; return; }
    inFlight = true;
    api().track().finally(() => { inFlight = false; if (again && grabbing) { again = false; track(); } });
  }
  document.addEventListener("mousemove", e => { if (grabbing && (e.buttons & 1)) track(); });
  document.addEventListener("mouseup", () => {
    if (!grabbing) return;
    grabbing = false;
    api().track().then(() => api().end());
  });
})();
