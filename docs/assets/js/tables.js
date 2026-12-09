// Column headers: definitions on hover or tap, and a floating copy of the header row while a long table scrolls.

import { $, $$ } from "./util.js";
import { app } from "./league.js";

// ---------------------------------------------------------------- column headers
// Definitions: a header's title shows in a popover, on hover with a mouse and on tap with a finger (the tap still
// sorts). The title moves to data-tip the first time, so the browser's own slower tooltip doesn't show as well.
const colTip = document.createElement("div");
colTip.className = "tooltip coltip";
colTip.setAttribute("role", "tooltip");
document.body.append(colTip);
let colTipTimer = 0, lastPointer = "mouse";
const headCell = (e) => (e.target.closest ? e.target.closest("thead th") : null);
function thDef(th) {
  if (th.title) {
    th.dataset.tip = th.title;
    th.setAttribute("aria-description", th.title);
    th.removeAttribute("title");
  }
  return th.dataset.tip || "";
}
function showColTip(th, ms) {
  clearTimeout(colTipTimer);
  const text = thDef(th);
  if (!text) { hideColTip(); return; }
  colTip.textContent = text;
  colTip.style.left = "0px";   // measure at full width, then place
  const r = th.getBoundingClientRect(), w = colTip.offsetWidth, h = colTip.offsetHeight;
  colTip.style.left = `${Math.max(8, Math.min(innerWidth - w - 8, r.left + r.width / 2 - w / 2))}px`;
  colTip.style.top = `${r.bottom + h + 12 > innerHeight ? Math.max(8, r.top - h - 6) : r.bottom + 6}px`;
  colTip.classList.add("show");
  if (ms) colTipTimer = setTimeout(hideColTip, ms);
}
function hideColTip() { clearTimeout(colTipTimer); colTip.classList.remove("show"); }
document.addEventListener("pointerdown", (e) => { lastPointer = e.pointerType || "mouse"; if (!headCell(e)) hideColTip(); }, true);
document.addEventListener("pointerover", (e) => { const th = e.pointerType === "mouse" && headCell(e); if (th) showColTip(th); });
document.addEventListener("pointerout", (e) => {
  const th = e.pointerType === "mouse" && headCell(e);
  if (th && !th.contains(e.relatedTarget)) hideColTip();
});
// Capture phase: this runs before the header's own click handler redraws the table and takes the header away.
document.addEventListener("click", (e) => {
  const th = e.isTrusted && lastPointer !== "mouse" && headCell(e);
  if (th) showColTip(th, 5000);
}, true);

// Floating header: once a table's header row scrolls off the top, a copy stays pinned there until the table ends.
// CSS sticky can't do this: .tbl-wrap scrolls sideways for wide tables, and that traps a sticky header inside it.
const fhead = document.createElement("div");
fhead.className = "fhead";
fhead.hidden = true;
fhead.setAttribute("aria-hidden", "true");
document.body.append(fhead);
let fhSrc = null, fhKey = "", fhFrame = 0;
function floatHead() {
  fhFrame = 0;
  const bar = $(".topbar");
  const top = bar && getComputedStyle(bar).position !== "static" ? Math.max(0, bar.getBoundingClientRect().bottom) : 0;
  const tbl = $$(".tbl-wrap > table").find((t) => {
    if (!t.tHead || !t.tHead.rows.length) return false;
    const r = t.getBoundingClientRect();
    return r.top < top && r.bottom > top + 2.5 * t.tHead.offsetHeight;   // its header is gone and rows still show
  });
  if (!tbl) { fhead.hidden = true; fhSrc = null; return; }
  const wrap = tbl.parentElement, wr = wrap.getBoundingClientRect();
  const tw = tbl.getBoundingClientRect().width;
  const ws = [...tbl.tHead.rows[0].cells].map((c) => c.getBoundingClientRect().width);
  const key = `${tw}|${ws}`;
  if (fhSrc !== tbl.tHead || fhKey !== key) {
    fhead.innerHTML = `<table class="${tbl.className}" style="width:${tw}px"><colgroup>${ws.map((w) => `<col style="width:${w}px">`).join("")}</colgroup>${tbl.tHead.outerHTML}</table>`;
    fhSrc = tbl.tHead; fhKey = key;
  }
  fhead.style.top = `${top}px`;
  fhead.style.left = `${wr.left + wrap.clientLeft}px`;
  fhead.style.width = `${wrap.clientWidth}px`;
  fhead.hidden = false;
  fhead.scrollLeft = wrap.scrollLeft;
}
const queueHead = () => { if (!fhFrame) fhFrame = requestAnimationFrame(floatHead); };
document.addEventListener("scroll", (e) => { if (e.target !== fhead) { hideColTip(); queueHead(); } }, { capture: true, passive: true });
addEventListener("resize", queueHead);
new MutationObserver(queueHead).observe(app, { childList: true, subtree: true });
fhead.addEventListener("click", (e) => {   // a click on the copy sorts the real table
  const th = e.target.closest("th"), src = fhSrc && th && fhSrc.rows[0].cells[th.cellIndex];
  if (src) { src.click(); floatHead(); }
});
