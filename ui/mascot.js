// Skye'ın karakteri: parlak cam bir insan figürü (baş + omuzlar), SVG ile çizilir.
// Sohbet penceresi (başlık, mesaj yanları, karşılama) bu çizimi kullanır.
// Renkler tema rengine (--bright) bağlı; bütün canlılık ui/mascot.css'teki animasyonlarla yapılır.
(function () {
  // gövde: yuvarlak omuzlu, aşağıda düz biten (baş 80,66 merkezli r=34 daire, boyna oturur);
  // iki yanında gövdenin arkasından sarkan yuvarlak kollar (sağ kol soldakinin aynası)
  const BODY = "M32 160 C30 126 46 100 66 95 Q80 101 94 95 C114 100 130 126 128 160 C128 167 124 170 117 170 L43 170 C36 170 32 167 32 160Z";
  const ARM = "M54 104 C36 106 22 122 18 146 C16 160 19 169 31 170 L50 170 C56 170 58 166 57 159 Z";
  const base = "color-mix(in srgb, var(--bright) 50%, #23252c)";     // cam gövde (tema renginde, göz almasın)
  const deep = "color-mix(in srgb, var(--bright) 34%, #0d0e12)";
  const lite = "color-mix(in srgb, var(--bright) 55%, #c8ccd4)";     // alttan / yandan yansıyan ışık (beyaz değil)
  const DEFS = `<svg width="0" height="0" style="position:absolute" aria-hidden="true"><defs>
    <radialGradient id="sk-head" cx="80" cy="52" r="44" gradientUnits="userSpaceOnUse">
      <stop offset="0" style="stop-color:${base}"/><stop offset=".75" style="stop-color:${deep}"/>
      <stop offset="1" style="stop-color:${deep}"/>
    </radialGradient>
    <linearGradient id="sk-body" x1="0" y1="96" x2="0" y2="170" gradientUnits="userSpaceOnUse">
      <stop offset="0" style="stop-color:${base}"/><stop offset=".45" style="stop-color:${deep}"/>
      <stop offset=".78" style="stop-color:${base}"/><stop offset="1" style="stop-color:${lite}"/>
    </linearGradient>
    <radialGradient id="sk-low" cx=".5" cy="1" r=".75">
      <stop offset="0" style="stop-color:${lite};stop-opacity:.55"/>
      <stop offset="1" style="stop-color:${lite};stop-opacity:0"/>
    </radialGradient>
    <radialGradient id="sk-side" cx=".5" cy=".5" r=".5">
      <stop offset="0" style="stop-color:${lite};stop-opacity:.45"/>
      <stop offset="1" style="stop-color:${lite};stop-opacity:0"/>
    </radialGradient>
    <linearGradient id="sk-arm" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0" style="stop-color:${lite}"/><stop offset=".28" style="stop-color:${base}"/>
      <stop offset="1" style="stop-color:${deep}"/>
    </linearGradient>
    <linearGradient id="sk-gloss" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="#fff" stop-opacity=".5"/><stop offset="1" stop-color="#fff" stop-opacity=".06"/>
    </linearGradient>
    <clipPath id="sk-clip-head"><circle cx="80" cy="66" r="34"/></clipPath>
    <clipPath id="sk-clip-body"><path d="${BODY}"/></clipPath>
  </defs></svg>`;
  document.body.insertAdjacentHTML("afterbegin", DEFS);

  // big: karşılama ekranındaki büyük hâli (gölge ve kabarcıklarla)
  window.skyeMascot = function (big) {
    const delay = (-Math.random() * 6).toFixed(2);      // her kopya kendi anında parlasın / dönsün
    return `<svg class="skye-svg${big ? " big" : ""}" viewBox="0 0 160 176" style="--d:${delay}s" aria-hidden="true">
      ${big ? `<ellipse class="sk-shadow" cx="80" cy="170" rx="50" ry="5"/>` : ""}
      ${big ? `<g class="sk-bubbles"><circle cx="146" cy="74" r="5"/><circle cx="152" cy="52" r="3"/><circle cx="12" cy="108" r="4"/></g>` : ""}
      <g class="sk-all">
        <g class="sk-body">
          <g class="sk-arms">
            <g class="sk-arm sk-arm-l">
              <path d="${ARM}" fill="url(#sk-arm)" class="sk-edge"/>
              <path d="M30 128 Q26 144 27 160" fill="none" stroke="#fff" stroke-opacity=".4" stroke-width="3" stroke-linecap="round"/>
            </g>
            <g transform="translate(160 0) scale(-1 1)"><g class="sk-arm sk-arm-r">
              <path d="${ARM}" fill="url(#sk-arm)" class="sk-edge"/>
              <path d="M30 128 Q26 144 27 160" fill="none" stroke="#fff" stroke-opacity=".4" stroke-width="3" stroke-linecap="round"/>
            </g></g>
          </g>
          <path d="${BODY}" fill="url(#sk-body)" class="sk-edge"/>
          <g clip-path="url(#sk-clip-body)">
            <ellipse cx="80" cy="168" rx="46" ry="22" fill="url(#sk-low)"/>
            <path d="M52 104 Q80 96 108 104 Q104 122 80 124 Q56 122 52 104Z" fill="url(#sk-gloss)" opacity=".32"/>
            <rect class="sk-shine" x="-40" y="90" width="26" height="90" fill="#fff" opacity=".07" transform="skewX(-20)"/>
          </g>
        </g>
        <g class="sk-head">
          <circle cx="80" cy="66" r="34" fill="url(#sk-head)" class="sk-edge"/>
          <g clip-path="url(#sk-clip-head)">
            <ellipse cx="80" cy="102" rx="28" ry="18" fill="url(#sk-low)"/>
            <ellipse cx="80" cy="48" rx="23" ry="14" fill="url(#sk-gloss)"/>
            <rect class="sk-shine" x="-30" y="28" width="18" height="80" fill="#fff" opacity=".08" transform="skewX(-20)"/>
          </g>
          <circle cx="80" cy="66" r="32" fill="none" stroke="#fff" stroke-opacity=".1" stroke-width="1.2"/>
        </g>
        <g class="sk-sparks"><path d="M128 22 l3 7 7 3 -7 3 -3 7 -3 -7 -7 -3 7 -3Z"/><path d="M30 30 l2 5 5 2 -5 2 -2 5 -2 -5 -5 -2 5 -2Z"/></g>
      </g>
      <g class="sk-think"><circle cx="122" cy="34" r="4.5"/><circle cx="134" cy="22" r="5.5"/><circle cx="148" cy="8" r="6.5"/></g>
      <g class="sk-mark"><text class="sk-q" x="120" y="36">?</text><text class="sk-x" x="124" y="36">!</text><text class="sk-hi" x="80" y="20" text-anchor="middle">mrb</text></g>
      <g class="sk-zz"><text x="116" y="34">z</text><text x="128" y="22">z</text><text x="140" y="10">z</text></g>
    </svg>`;
  };

  // üstüne gelince tepki bir kez baştan sona oynar: fare hemen çekilse de "?" yavaşça saydamlaşıp kaybolur,
  // baş eski duruşuna döner (CSS :hover fare çekilince animasyonu yarıda keserdi)
  // selamlar arayüz diline göre (i18n.js <html lang>'ı ayarlar)
  const GREETS = { tr: ["slm", "nbr", "mrb"], en: ["hi", "hey", "yo", "sup"] };
  // sınıf, animasyon gerçekten bitince kalkar (sayfa yoğunken animasyon geç başlasa da yarıda kesilmez)
  document.addEventListener("mouseover", (e) => {
    const svg = e.target.closest && e.target.closest(".skye-svg");
    if (!svg || svg.classList.contains("sk-react")) return;
    const hi = svg.querySelector(".sk-hi");               // başlıktaki ikon "?" yerine selam verir
    const g = GREETS[document.documentElement.lang] || GREETS.tr;
    if (hi) hi.textContent = g[Math.floor(Math.random() * g.length)];
    svg.classList.add("sk-react");
    const done = () => { clearTimeout(t); svg.removeEventListener("animationend", onEnd); svg.classList.remove("sk-react"); };
    const onEnd = (ev) => { if (ev.animationName === "sk-curious") done(); };
    const t = setTimeout(done, 5000);                     // yedek: animasyon hiç çalışmazsa (düşünürken vb.)
    svg.addEventListener("animationend", onEnd);
  });
})();
