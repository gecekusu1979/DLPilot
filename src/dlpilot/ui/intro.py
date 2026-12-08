"""Opening animation (assets/intro.html) as a full-screen layer with a skip button.

The layer is added to the Streamlit *page* (window.parent), not to the
throwaway component iframe, the same way ``theme.CURSOR_JS`` adds the
cursor, so it survives reruns. The app renders it once per browser session
(``st.session_state``); a rerun does not play it again, a new tab does.

In layer mode the animation plays one round (~16.5 s) and closes by itself;
"Geç ⏭", Esc and Enter close it at once. The file's own click-to-replay and
its hint are replaced so a click cannot restart it. ``DLPILOT_INTRO=0``
turns it off.
"""
from __future__ import annotations

import base64
from functools import lru_cache
import json
import os
from pathlib import Path

INTRO_FILE = Path(__file__).with_name("assets") / "intro.html"
DURATION_MS = 16_600  # one round: letters, zoom, selection box, fade-out (T = 17.3 s, faded by 16.2 s)


def intro_enabled() -> bool:
    return os.getenv("DLPILOT_INTRO", "1").strip().lower() not in {"0", "false", "no", "off"}


@lru_cache(maxsize=2)
def _layer_html(lang: str = "tr") -> str:
    from .strings import translate

    html = INTRO_FILE.read_text(encoding="utf-8")
    edits = (
        # one round only, no loop
        ("const t=((now-t0)/1000)%T,", "const t=Math.min((now-t0)/1000,T-.01),"),
        # a click must not restart it (the skip button is outside this frame)
        ("addEventListener('pointerdown',()=>{t0=performance.now()});", ""),
        ("dokun / tıkla → yeniden oynat", translate("Geçmek için Geç'e basın ya da Esc", lang)),
        # Esc / Enter also work while the focus is inside the animation
        ("</script>", "addEventListener('keydown',e=>{if(e.key==='Escape'||e.key==='Enter')"
                      "{try{parent.dpIntroClose()}catch(_){}}});\n</script>"),
    )
    for old, new in edits:
        if old in html:
            html = html.replace(old, new, 1)
    return html


_SCRIPT = r"""
<script>
function dpIntro(b64, duration, skipLabel, ariaLabel) {
  const doc = document;
  if (doc.getElementById("dp-intro")) return;
  const html = new TextDecoder().decode(Uint8Array.from(atob(b64), c => c.charCodeAt(0)));
  const layer = doc.createElement("div");
  layer.id = "dp-intro";
  layer.setAttribute("role", "dialog");
  layer.setAttribute("aria-label", ariaLabel);
  layer.style.cssText = "position:fixed;inset:0;z-index:2147483000;background:#f6f2f0;" +
    "transition:opacity .45s ease;opacity:1";
  const frame = doc.createElement("iframe");
  frame.title = "DLPilot intro";
  frame.style.cssText = "border:0;width:100%;height:100%;display:block";
  frame.srcdoc = html;
  const skip = doc.createElement("button");
  skip.id = "dp-intro-skip";
  skip.type = "button";
  skip.textContent = skipLabel;
  skip.style.cssText = "position:fixed;right:24px;bottom:24px;z-index:2147483001;padding:10px 20px;" +
    "border:0;border-radius:999px;background:#d62d2d;color:#fff;font:600 15px system-ui,sans-serif;" +
    "box-shadow:0 6px 18px rgba(214,45,45,.35);cursor:pointer";
  let closed = false;
  function close() {
    if (closed) return;
    closed = true;
    doc.removeEventListener("keydown", onKey, true);
    layer.style.opacity = "0";
    setTimeout(() => layer.remove(), 460);
  }
  function onKey(e) { if (e.key === "Escape" || e.key === "Enter") { e.preventDefault(); close(); } }
  skip.addEventListener("click", close);
  doc.addEventListener("keydown", onKey, true);
  window.dpIntroClose = close;
  layer.appendChild(frame);
  layer.appendChild(skip);
  doc.body.appendChild(layer);
  skip.focus();
  setTimeout(close, duration);
}
(function () {
  const parentDoc = window.parent.document;
  const tag = parentDoc.createElement("script");
  tag.textContent = "(" + dpIntro.toString() + ")(" + JSON.stringify(__B64__) + ", " + __MS__ + ", "
    + JSON.stringify(__SKIP__) + ", " + JSON.stringify(__ARIA__) + ");";
  parentDoc.head.appendChild(tag);
  tag.remove();
})();
</script>
"""


@lru_cache(maxsize=2)
def _script_body(lang: str = "tr") -> str:
    from .strings import translate

    b64 = base64.b64encode(_layer_html(lang).encode("utf-8")).decode("ascii")
    return (_SCRIPT.replace("__B64__", json.dumps(b64)).replace("__MS__", str(DURATION_MS))
            .replace("__SKIP__", json.dumps(translate("Geç ⏭", lang), ensure_ascii=False))
            .replace("__ARIA__", json.dumps(translate("DLPilot açılış animasyonu", lang), ensure_ascii=False)))


def intro_script(nonce: str = "", lang: str = "tr") -> str:
    """HTML for ``components.html``; a different ``nonce`` makes Streamlit mount it again (replay)."""
    return _script_body(lang) + f"<!-- {nonce} -->"
