(function () {
  const doc = document;
  const win = window;
  if (!win.matchMedia || !win.matchMedia("(pointer: fine)").matches ||
      doc.getElementById("dp-cursor-dot")) {
    return;
  }

  const reducedMotion = win.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const style = doc.createElement("style");
  style.id = "dp-cursor-style";
  style.textContent = `
    body.dp-cursor-on, body.dp-cursor-on * { cursor: none !important; }
    body.dp-cursor-on input:not([type="checkbox"]):not([type="radio"]),
    body.dp-cursor-on textarea, body.dp-cursor-on [contenteditable="true"] { cursor: text !important; }
    .dp-cursor { position: fixed; top: 0; left: 0; border-radius: 50%;
      pointer-events: none; z-index: 2147483647; opacity: 0;
      transition: opacity .25s ease, scale .2s ease,
                  border-color .2s ease, background-color .2s ease; }
    #dp-cursor-dot { width: 7px; height: 7px; background: #CF2E2E; }
    #dp-cursor-ring { width: 34px; height: 34px; border: 1.5px solid rgba(207,46,46,.4); }
    #dp-cursor-ring.is-hover { scale: 1.35; border-color: rgba(207,46,46,.8);
      background: rgba(207,46,46,.06); }
    #dp-cursor-ring.is-down { scale: .76; }
    @media (prefers-reduced-motion: reduce) { .dp-cursor { transition: opacity .2s; } }
  `;
  doc.head.appendChild(style);

  const dot = doc.createElement("div");
  dot.id = "dp-cursor-dot";
  dot.className = "dp-cursor";
  dot.setAttribute("aria-hidden", "true");
  const ring = doc.createElement("div");
  ring.id = "dp-cursor-ring";
  ring.className = "dp-cursor";
  ring.setAttribute("aria-hidden", "true");
  doc.body.append(dot, ring);
  doc.body.classList.add("dp-cursor-on");

  const interactive = 'a, button, [role="button"], [role="tab"], [role="option"], label, ' +
    'summary, select, input[type="checkbox"], input[type="radio"], [role="switch"], [role="slider"]';
  const textual = 'input:not([type="checkbox"]):not([type="radio"]), textarea, [contenteditable="true"]';
  let x = -100, y = -100, rx = -100, ry = -100, visible = false;

  doc.addEventListener("mousemove", function (event) {
    x = event.clientX;
    y = event.clientY;
    dot.style.transform = `translate(${x}px, ${y}px) translate(-50%, -50%)`;
    const target = event.target;
    const inTextField = target.closest && target.closest(textual);
    const show = !inTextField;
    if (show !== visible) {
      visible = show;
      dot.style.opacity = ring.style.opacity = show ? "1" : "0";
    }
    ring.classList.toggle("is-hover", !!(target.closest && target.closest(interactive)));
    if (reducedMotion) {
      ring.style.transform = `translate(${x}px, ${y}px) translate(-50%, -50%)`;
    }
  }, { passive: true });

  doc.addEventListener("mousedown", function () { ring.classList.add("is-down"); });
  doc.addEventListener("mouseup", function () { ring.classList.remove("is-down"); });
  doc.addEventListener("mouseleave", function () {
    visible = false;
    dot.style.opacity = ring.style.opacity = "0";
  });

  if (!reducedMotion) {
    (function followPointer() {
      rx += (x - rx) * .18;
      ry += (y - ry) * .18;
      ring.style.transform = `translate(${rx}px, ${ry}px) translate(-50%, -50%)`;
      win.requestAnimationFrame(followPointer);
    })();
  }
})();
