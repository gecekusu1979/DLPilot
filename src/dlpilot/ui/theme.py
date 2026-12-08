"""Visual system for the DLPilot Streamlit UI.

Palet: sıcak açık gri zemin, koyu mürekkep metin ve tek güçlü kırmızı vurgu.
Beyaz, büyük köşe yarıçaplı kartlar yumuşak gölgeyle yükselir; ana eylemler
hap biçimli kırmızı düğmelerdir. Yazı: başlıklarda Outfit (800), metinde
Plus Jakarta Sans; e-posta belgesi okunabilirlik için Source Serif 4 ile
gösterilir. Üçü de Türkçe karakterleri tam destekler.
"""
from functools import lru_cache

# Özel imleç: işaretçide küçük kırmızı nokta, arkasından yumuşakça gelen ince
# kırmızı halka; tıklanabilir öğelerde halka büyür. Metin alanlarında ve dokunmatik
# cihazlarda sistem imleci kalır. Streamlit bileşen iframe'inden ana sayfaya bir
# kez eklenir (yeniden çalıştırmalarda tekrar kurulmaz).
CURSOR_JS = r"""
<script>
// The code runs inside the main page (not this throwaway iframe), so it keeps
// working after Streamlit re-renders and removes the iframe.
function dpCursor() {
  const doc = document;
  const win = window;
  if (doc.getElementById("dp-cursor-dot")) return;
  if (!win.matchMedia("(pointer: fine)").matches) return;

  const style = doc.createElement("style");
  style.id = "dp-cursor-style";
  style.textContent = `
    body.dp-cursor-on, body.dp-cursor-on * { cursor: none !important; }
    body.dp-cursor-on input, body.dp-cursor-on textarea,
    body.dp-cursor-on [contenteditable="true"] { cursor: text !important; }
    .dp-cursor { position: fixed; top: 0; left: 0; border-radius: 50%;
      pointer-events: none; z-index: 2147483647; opacity: 0;
      transition: opacity .25s ease, width .2s ease, height .2s ease,
                  border-color .2s ease, background-color .2s ease; }
    #dp-cursor-dot { width: 7px; height: 7px; background: #CF2E2E; }
    #dp-cursor-ring { width: 34px; height: 34px; border: 1.5px solid rgba(207,46,46,.4); }
    #dp-cursor-ring.is-hover { width: 46px; height: 46px; border-color: rgba(207,46,46,.8);
      background: rgba(207,46,46,.06); }
    #dp-cursor-ring.is-down { width: 26px; height: 26px; }
    @media (prefers-reduced-motion: reduce) { .dp-cursor { transition: opacity .2s; } }
  `;
  doc.head.appendChild(style);

  const dot = doc.createElement("div");
  dot.id = "dp-cursor-dot"; dot.className = "dp-cursor";
  const ring = doc.createElement("div");
  ring.id = "dp-cursor-ring"; ring.className = "dp-cursor";
  doc.body.append(dot, ring);
  doc.body.classList.add("dp-cursor-on");

  const interactive = 'a, button, [role="button"], [role="tab"], [role="option"], label, ' +
    'summary, select, [data-baseweb="select"], [data-testid="stFileUploaderDropzone"], ' +
    'input[type="checkbox"], input[type="radio"], [role="switch"], [role="slider"]';
  const textual = 'input:not([type="checkbox"]):not([type="radio"]), textarea, [contenteditable="true"]';
  let x = -100, y = -100, rx = -100, ry = -100, visible = false;

  doc.addEventListener("mousemove", (e) => {
    x = e.clientX; y = e.clientY;
    dot.style.transform = `translate(${x}px, ${y}px) translate(-50%, -50%)`;
    const t = e.target;
    const inText = t.closest && t.closest(textual);
    const show = !inText;
    if (show !== visible) { visible = show; dot.style.opacity = ring.style.opacity = show ? "1" : "0"; }
    ring.classList.toggle("is-hover", !!(t.closest && t.closest(interactive)));
  }, { passive: true });
  doc.addEventListener("mousedown", () => ring.classList.add("is-down"));
  doc.addEventListener("mouseup", () => ring.classList.remove("is-down"));
  doc.addEventListener("mouseleave", () => { visible = false; dot.style.opacity = ring.style.opacity = "0"; });

  (function follow() {
    rx += (x - rx) * 0.18; ry += (y - ry) * 0.18;
    ring.style.transform = `translate(${rx}px, ${ry}px) translate(-50%, -50%)`;
    win.requestAnimationFrame(follow);
  })();
}
(function () {
  const parentDoc = window.parent.document;
  if (parentDoc.getElementById("dp-cursor-script")) return;
  const tag = parentDoc.createElement("script");
  tag.id = "dp-cursor-script";
  tag.textContent = "(" + dpCursor.toString() + ")();";
  parentDoc.head.appendChild(tag);
})();
</script>
"""

CSS = r"""
@import url('https://fonts.googleapis.com/css2?family=Outfit:wght@500;600;700;800&family=Plus+Jakarta+Sans:wght@400;500;600;700;800&family=Source+Serif+4:opsz,wght@8..60,400;8..60,600&display=swap');

:root {
  --dp-paper: #F5F4F2;
  --dp-sheet: #FFFFFF;
  --dp-ink: #0C0E14;
  --dp-text: #3D4552;
  --dp-graphite: #646D7A;
  --dp-rule: #E6E3DF;
  --dp-accent: #CF2E2E;
  --dp-accent-soft: rgba(207, 46, 46, 0.08);
  --dp-accent-strong: #CF2E2E; /* button fill: white text stays AA in both themes */
  --dp-redact: #0C0E14;
  --dp-redact-text: #F3B4B4;
  --dp-allow: #17824F;
  --dp-mask: #B36B00;
  --dp-quarantine: #7A3FB0;
  --dp-block: #CF2E2E;
  --dp-escalate: #2459B8;
  --dp-head: 'Outfit', 'Segoe UI', system-ui, sans-serif;
  --dp-ui: 'Plus Jakarta Sans', 'Segoe UI', system-ui, sans-serif;
  --dp-doc: 'Source Serif 4', Georgia, 'Times New Roman', serif;
  --dp-card-shadow: 0 24px 48px -16px rgba(16, 24, 40, 0.14), 0 8px 16px -10px rgba(16, 24, 40, 0.08);
  --dp-radius: 28px;
}

/* ---------- canvas */
.stApp, [data-testid="stAppViewContainer"] { background: var(--dp-paper); color: var(--dp-text); }
.stApp, .stApp p, .stApp label, .stApp input, .stApp textarea, .stApp button, .stApp li { font-family: var(--dp-ui); }
.stApp h1, .stApp h2, .stApp h3, .stApp h4, .stApp h5 {
  font-family: var(--dp-head); color: var(--dp-ink); font-weight: 800; letter-spacing: -0.02em;
}
[data-testid="stHeader"] { background: transparent; }
.block-container { max-width: 1180px; padding-top: 2.5rem; padding-bottom: 3rem; }
.stApp h3 { font-size: 1.6rem; margin-top: 1.5rem; }
.stApp h4 { font-size: 1.1rem; }
.stApp h5 { font-size: 1.15rem; margin-top: 1.75rem; }

/* sidebar as a floating white panel */
[data-testid="stSidebar"] { background: var(--dp-sheet); border-right: 1px solid var(--dp-rule); }
[data-testid="stSidebar"] h3 {
  font-family: var(--dp-ui); font-size: 0.72rem; font-weight: 800; text-transform: uppercase;
  letter-spacing: 0.12em; color: var(--dp-graphite); margin-top: 0.5rem;
}

/* inputs: soft, rounded */
.stApp textarea, .stApp input, [data-baseweb="select"] > div {
  border-radius: 16px !important; background: var(--dp-sheet);
}
.stApp textarea { font-family: var(--dp-doc); font-size: 1rem; line-height: 1.6; }
[data-testid="stTextArea"] > div > div, [data-testid="stTextInput"] > div > div { border-radius: 16px; }
.stApp :focus-visible { outline: 2px solid var(--dp-accent); outline-offset: 2px; }
[data-testid="stFileUploaderDropzone"] {
  border-radius: 20px; background: var(--dp-sheet); border: 1.5px dashed var(--dp-rule);
}

/* buttons: pill, red primary with a soft red glow */
.stButton button, .stDownloadButton button {
  border-radius: 100px; font-family: var(--dp-head); font-weight: 700;
  padding: 0.6rem 1.4rem; border: 1.5px solid var(--dp-rule); background: var(--dp-sheet); color: var(--dp-ink);
  transition: transform 120ms ease, box-shadow 120ms ease;
}
.stButton button:hover, .stDownloadButton button:hover { border-color: var(--dp-accent); color: var(--dp-accent); }
.stButton button[kind="primary"] {
  background: var(--dp-accent-strong); border-color: var(--dp-accent-strong); color: #fff;
  box-shadow: 0 8px 20px -8px rgba(207, 46, 46, 0.55);
}
.stButton button[kind="primary"]:hover {
  background: #B82424; border-color: #B82424; color: #fff; transform: translateY(-1px);
  box-shadow: 0 12px 24px -8px rgba(207, 46, 46, 0.6);
}
.stButton button:disabled { box-shadow: none; opacity: 0.5; }

/* tabs: bold labels, red active underline */
.stTabs [data-baseweb="tab-list"] { gap: 0.25rem; border-bottom: 1px solid var(--dp-rule); }
.stTabs [data-baseweb="tab"] {
  font-family: var(--dp-head); font-weight: 700; color: var(--dp-ink); padding: 0.6rem 0.9rem;
  border-radius: 12px 12px 0 0;
}
.stTabs [data-baseweb="tab"] p { font-family: var(--dp-head); font-weight: 700; font-size: 0.98rem; }
.stTabs [aria-selected="true"] { color: var(--dp-accent); background: var(--dp-accent-soft); }
.stTabs [aria-selected="true"] p { color: var(--dp-accent); }
.stTabs [data-baseweb="tab-highlight"] { background: var(--dp-accent); height: 3px; border-radius: 3px; }

/* metrics and tables as cards */
[data-testid="stMetric"] {
  background: var(--dp-sheet); border-radius: 22px; padding: 1rem 1.2rem; box-shadow: var(--dp-card-shadow);
}
[data-testid="stMetricLabel"] p {
  font-size: 0.72rem; font-weight: 800; text-transform: uppercase; letter-spacing: 0.1em; color: var(--dp-graphite);
}
[data-testid="stMetricValue"] { font-family: var(--dp-head); font-weight: 800; color: var(--dp-ink); }
[data-testid="stDataFrame"] { border-radius: 20px; overflow: hidden; box-shadow: var(--dp-card-shadow); }
[data-testid="stAlert"] { border-radius: 18px; }

/* ---------- hero */
.dp-mast { margin: 0 0 2rem; max-width: 70ch; }
.dp-badge {
  display: inline-flex; align-items: center; gap: 0.55rem; background: var(--dp-sheet);
  border-radius: 100px; padding: 0.35rem 1rem 0.35rem 0.35rem; box-shadow: 0 1px 2px rgba(16, 24, 40, 0.06);
  font-size: 0.72rem; font-weight: 800; letter-spacing: 0.12em; text-transform: uppercase; color: var(--dp-ink);
}
.dp-badge::before {
  content: ""; width: 1.55rem; height: 1.55rem; border-radius: 50%; background: var(--dp-accent);
  box-shadow: 0 6px 14px -6px rgba(207, 46, 46, 0.7);
}
.dp-mark {
  font-family: var(--dp-head); font-weight: 800; font-size: 3.3rem; line-height: 1.04;
  letter-spacing: -0.045em; color: var(--dp-ink); margin: 1.1rem 0 0;
}
.dp-mark em { font-style: normal; color: var(--dp-accent); }
.dp-mast p { margin: 0.9rem 0 0; color: var(--dp-text); font-size: 1.05rem; line-height: 1.6; max-width: 60ch; }

/* ---------- the document */
.dp-doc {
  background: var(--dp-sheet); border-radius: var(--dp-radius); padding: 2rem 2.25rem;
  font-family: var(--dp-doc); font-size: 1.06rem; line-height: 1.85; color: var(--dp-ink);
  white-space: pre-wrap; overflow-wrap: anywhere; max-width: 74ch; box-shadow: var(--dp-card-shadow);
}
.dp-redact {
  background: var(--dp-redact); color: var(--dp-redact-text); border-radius: 6px;
  padding: 0.08em 0.45em; font-family: var(--dp-ui); font-size: 0.78em; font-weight: 700;
  letter-spacing: 0.02em; white-space: nowrap; -webkit-box-decoration-break: clone; box-decoration-break: clone;
}
.dp-redact.is-open {
  background: var(--dp-accent-soft); color: var(--dp-ink); padding: 0 0.15em; font: inherit; letter-spacing: 0;
  white-space: normal; border-bottom: 0.2em solid var(--dp-accent); border-radius: 4px 4px 0 0;
}
.dp-redact-tag {
  font-family: var(--dp-ui); font-size: 0.66em; font-weight: 800; color: var(--dp-accent);
  margin-left: 0.3em; vertical-align: 0.15em;
}
.dp-empty {
  background: var(--dp-sheet); border-radius: var(--dp-radius); padding: 1.6rem 2rem;
  color: var(--dp-graphite); max-width: 74ch; line-height: 1.6; border: 1.5px dashed var(--dp-rule);
}

.dp-side-title { font-family: var(--dp-head); font-weight: 800; font-size: 1.15rem; color: var(--dp-ink); margin: 0.25rem 0 0.75rem; }
.dp-tally { list-style: none; padding: 0.4rem 1rem; margin: 0 0 1rem; background: var(--dp-sheet); border-radius: 22px; box-shadow: var(--dp-card-shadow); }
.dp-tally li { display: flex; align-items: center; gap: 0.75rem; padding: 0.55rem 0; color: var(--dp-ink); font-weight: 500; }
.dp-tally li + li { border-top: 1px solid var(--dp-rule); }
.dp-count {
  font-family: var(--dp-head); font-weight: 800; min-width: 1.9rem; height: 1.9rem; border-radius: 50%;
  display: inline-flex; align-items: center; justify-content: center; background: var(--dp-accent-soft); color: var(--dp-accent);
}

/* ---------- verdict: the stamp */
.dp-rule { border-top: 1px solid var(--dp-rule); margin: 2.5rem 0 2rem; }
.dp-verdict { display: flex; align-items: center; gap: 1.5rem; flex-wrap: wrap; margin-bottom: 1rem; }
.dp-stamp {
  --c: var(--dp-escalate);
  display: inline-block; color: var(--c); border: 3px solid var(--c); border-radius: 14px;
  box-shadow: inset 0 0 0 3px var(--dp-paper), inset 0 0 0 4.5px var(--c);
  padding: 0.6rem 1.2rem 0.55rem; font-family: var(--dp-head); font-weight: 800;
  font-size: 1.75rem; letter-spacing: 0.06em; line-height: 1; transform: rotate(-4deg); opacity: 0.94;
}
.dp-stamp--allow { --c: var(--dp-allow); }
.dp-stamp--mask { --c: var(--dp-mask); }
.dp-stamp--quarantine { --c: var(--dp-quarantine); }
.dp-stamp--block { --c: var(--dp-block); }
.dp-stamp--escalate { --c: var(--dp-escalate); }
.dp-land { animation: dp-land 420ms cubic-bezier(.2, .9, .25, 1.2) both; }
@keyframes dp-land {
  0% { transform: rotate(-11deg) scale(1.9); opacity: 0; }
  70% { opacity: 0.95; }
  100% { transform: rotate(-4deg) scale(1); opacity: 0.94; }
}
@media (prefers-reduced-motion: reduce) { .dp-land { animation: none; } }
.dp-verdict-text { margin: 0; font-family: var(--dp-head); font-size: 1.25rem; font-weight: 700; color: var(--dp-ink); max-width: 36ch; }
.dp-rationale { font-size: 1.02rem; line-height: 1.75; max-width: 66ch; margin: 0.5rem 0 1rem; color: var(--dp-text); }
.dp-note { color: var(--dp-graphite); margin: 0; }
.dp-note--wait {
  display: inline-block; color: var(--dp-accent); font-weight: 700; background: var(--dp-accent-soft);
  border-radius: 14px; padding: 0.6rem 0.9rem;
}

.dp-risk {
  --c: var(--dp-graphite); background: var(--dp-sheet); border-radius: var(--dp-radius);
  padding: 1.35rem 1.5rem; box-shadow: var(--dp-card-shadow);
}
.dp-risk--low { --c: var(--dp-allow); }
.dp-risk--medium { --c: var(--dp-mask); }
.dp-risk--high { --c: var(--dp-block); }
.dp-risk--critical { --c: var(--dp-block); }
.dp-risk-head {
  display: flex; justify-content: space-between; align-items: baseline; font-size: 0.75rem;
  font-weight: 800; text-transform: uppercase; letter-spacing: 0.1em; color: var(--dp-graphite);
}
.dp-risk-score { font-family: var(--dp-head); font-size: 2.3rem; font-weight: 800; color: var(--c); letter-spacing: -0.03em; text-transform: none; }
.dp-risk-score small { font-size: 0.45em; font-weight: 600; color: var(--dp-graphite); }
.dp-meter { height: 8px; background: var(--dp-paper); border-radius: 100px; margin: 0.6rem 0 1rem; overflow: hidden; }
.dp-meter span { display: block; height: 100%; background: var(--c); border-radius: 100px; }
.dp-factors { margin: 0; padding-left: 1.1rem; color: var(--dp-text); line-height: 1.65; }
.dp-factors li::marker { color: var(--c); }

/* ---------- citations */
.dp-cites { list-style: none; counter-reset: cite; padding: 0; margin: 0.25rem 0 0.75rem; max-width: 78ch; display: grid; gap: 0.9rem; }
.dp-cites li {
  counter-increment: cite; background: var(--dp-sheet); border-radius: 22px; padding: 1.1rem 1.35rem 1.2rem;
  box-shadow: var(--dp-card-shadow);
}
.dp-cite-head { display: flex; justify-content: space-between; gap: 1rem; flex-wrap: wrap; align-items: center; }
.dp-cite-head strong { font-family: var(--dp-head); font-weight: 800; color: var(--dp-ink); }
.dp-cite-head strong::before { content: counter(cite) ". "; color: var(--dp-accent); }
.dp-cite-id {
  font-size: 0.7rem; font-weight: 800; letter-spacing: 0.1em; text-transform: uppercase;
  color: var(--dp-accent); background: var(--dp-accent-soft); border-radius: 100px; padding: 0.2rem 0.65rem;
}
.dp-cite-title { margin: 0.35rem 0; font-weight: 600; color: var(--dp-ink); }
.dp-cite-text { font-family: var(--dp-doc); line-height: 1.7; margin: 0 0 0.5rem; color: var(--dp-text); }
.dp-cites a { color: var(--dp-accent); font-weight: 700; font-size: 0.92rem; text-decoration: none; }
.dp-cites a::after { content: " →"; }

.dp-muted { color: var(--dp-graphite); line-height: 1.6; }
.dp-foot { margin-top: 3rem; padding-top: 1.1rem; border-top: 1px solid var(--dp-rule); color: var(--dp-graphite); font-size: 0.88rem; }

@media (max-width: 640px) {
  .dp-mark { font-size: 2.3rem; }
  .dp-doc { padding: 1.25rem 1rem; border-radius: 20px; }
  .dp-stamp { font-size: 1.35rem; }
}
"""


# Dark palette. Contrast (WCAG AA, 4.5:1 for text): ink #ECEBE8 / text #C9CDD4 /
# graphite #A3ACB8 on sheet #1B1E26 and paper #111318; accent #F06464 on the
# same backgrounds; white on the primary button fill #CF2E2E.
DARK_VARS = r"""
  --dp-paper: #111318;
  --dp-sheet: #1B1E26;
  --dp-ink: #ECEBE8;
  --dp-text: #C9CDD4;
  --dp-graphite: #A3ACB8;
  --dp-rule: #2F3440;
  --dp-accent: #F06464;
  --dp-accent-soft: rgba(240, 100, 100, 0.14);
  --dp-redact: #000000;
  --dp-redact-text: #F7C1C1;
  --dp-allow: #4CC98C;
  --dp-mask: #F0A93B;
  --dp-quarantine: #BE95F2;
  --dp-block: #F06464;
  --dp-escalate: #7FA8F5;
  --dp-card-shadow: 0 24px 48px -16px rgba(0, 0, 0, 0.55), 0 8px 16px -10px rgba(0, 0, 0, 0.45);
"""


@lru_cache(maxsize=3)
def theme_css(theme: str) -> str:
    """Page CSS for "light", "dark" or "system" (follows prefers-color-scheme)."""
    if theme == "dark":
        return CSS + ":root {" + DARK_VARS + "}"
    if theme == "system":
        return CSS + "@media (prefers-color-scheme: dark) { :root {" + DARK_VARS + "} }"
    return CSS
