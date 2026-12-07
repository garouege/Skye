// Skye'ın cevaplarını güvenli biçimde HTML'e çevirir (küçük Markdown çevirici, dış kütüphane yok).
// Önce her şey kaçışlanır (escape); sonra yalnızca bilinen işaretler etikete dönüşür.
(function () {
  const esc = s => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

  function inline(s) {
    s = esc(s);
    const codes = [];
    s = s.replace(/`([^`\n]+)`/g, (_, c) => { codes.push(c); return "\u0000" + (codes.length - 1) + "\u0000"; });
    s = s.replace(/\[([^\]\n]+)\]\((https?:\/\/[^\s)]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>');
    s = s.replace(/(^|[\s(])(https?:\/\/[^\s<)]+[^\s<).,;:!?])/g, '$1<a href="$2" target="_blank" rel="noopener">$2</a>');
    s = s.replace(/\*\*([^*\n]+?)\*\*/g, "<strong>$1</strong>");
    s = s.replace(/\*\*([^*\n]+)$/g, "<strong>$1</strong>");                 // yazılırken kapanmamış kalın
    s = s.replace(/(^|[^\w*])\*(?!\s)([^*\n]+?)\*(?!\w)/g, "$1<em>$2</em>");
    s = s.replace(/\u0000(\d+)\u0000/g, (_, i) => "<code>" + codes[+i] + "</code>");
    return s;
  }

  function table(rows) {
    const cells = r => r.trim().replace(/^\||\|$/g, "").split("|").map(c => c.trim());
    const head = cells(rows[0]);
    const body = rows.slice(2).map(cells);
    return "<div class=\"tbl\"><table><thead><tr>" + head.map(c => "<th>" + inline(c) + "</th>").join("") +
      "</tr></thead><tbody>" + body.map(r => "<tr>" + r.map(c => "<td>" + inline(c) + "</td>").join("") + "</tr>").join("") +
      "</tbody></table></div>";
  }

  function blocks(text) {
    const lines = text.split("\n");
    let out = "", para = [], list = null;
    const flushPara = () => { if (para.length) { out += "<p>" + inline(para.join(" ")) + "</p>"; para = []; } };
    const flushList = () => { if (list) { out += `<${list.tag}${list.start && list.start !== "1" ? ` start="${+list.start}"` : ""}>` + list.items.map(i => "<li>" + inline(i) + "</li>").join("") + `</${list.tag}>`; list = null; } };
    for (let i = 0; i < lines.length; i++) {
      const raw = lines[i], line = raw.trim();
      let m;
      if (!line) { flushPara(); flushList(); continue; }
      if (line.startsWith("|") && i + 1 < lines.length && /^\s*\|?\s*:?-{2,}/.test(lines[i + 1])) {
        flushPara(); flushList();
        const rows = [];
        while (i < lines.length && lines[i].trim().startsWith("|")) rows.push(lines[i++]);
        i--;
        out += table(rows);
        continue;
      }
      if ((m = line.match(/^(#{1,6})\s+(.*)$/))) {
        flushPara(); flushList();
        const n = Math.min(m[1].length + 1, 4);
        out += `<h${n}>` + inline(m[2].replace(/\*\*/g, "")) + `</h${n}>`;
        continue;
      }
      if (/^(-{3,}|\*{3,})$/.test(line)) { flushPara(); flushList(); out += "<hr>"; continue; }
      if ((m = line.match(/^[-*•–]\s+(.*)$/))) {
        flushPara();
        if (!list || list.tag !== "ul") { flushList(); list = { tag: "ul", items: [] }; }
        list.items.push(m[1]);
        continue;
      }
      if ((m = line.match(/^(\d{1,3})[.)]\s+(.*)$/))) {
        flushPara();
        if (!list || list.tag !== "ol") { flushList(); list = { tag: "ol", items: [], start: m[1] }; }
        list.items.push(m[2]);
        continue;
      }
      if ((m = line.match(/^>\s?(.*)$/))) { flushPara(); flushList(); out += "<blockquote>" + inline(m[1]) + "</blockquote>"; continue; }
      if (list && /^\s{2,}/.test(raw)) { list.items[list.items.length - 1] += " " + line; continue; }   // maddenin devamı
      flushList();
      para.push(line);
    }
    flushPara(); flushList();
    return out;
  }

  window.renderMarkdown = function (text) {
    text = (text || "").replace(/\r/g, "")
      .replace(/\[\[[^\]]*\]\]/g, "")       // Skye'ın iç komutları görünmesin
      .replace(/\[\[[^\]]*$/, "");          // yazılırken yarım kalan komut
    const parts = text.split(/```([\w+#-]*)[ \t]*\n?([\s\S]*?)(?:```|$)/);
    let html = "";
    for (let i = 0; i < parts.length; i += 3) {
      if (parts[i].trim()) html += blocks(parts[i]);
      if (i + 2 < parts.length) {
        const lang = parts[i + 1] || "", code = parts[i + 2].replace(/\n$/, "");
        html += `<div class="code"><div class="code-bar"><span>${esc(lang || "kod")}</span>` +
          `<button class="copy" type="button" title="Kodu kopyala">Kopyala</button></div><pre><code>${esc(code)}</code></pre></div>`;
      }
    }
    return html;
  };
})();
