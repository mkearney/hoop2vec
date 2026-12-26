// A chart with a team at every point (Styles, and football's EPA). The teams a page is about show their logos, and the
// rest are faint dots. Picking another axis or season moves every one of them to its new place.

import { $, $$, esc, clamp } from "../js/util.js";
import { showTip, hideTip } from "../js/tooltip.js";
import { logo } from "./colors.js";
import { ICON } from "./parts.js";
import { open, calm } from "./shell.js";

// words at the end of an axis, with an arrow that points the way
const way = (dir, text) => (text ? `<span class="way ${dir}">${dir === "left" || dir === "down" ? ICON.right : ""}${esc(text)}${dir === "right" || dir === "up" ? ICON.right : ""}</span>` : "<span></span>");
// The chart's place on the page, filled in by draw() once it has a width. x and y: { name: the axis's name or its menu,
// or "" when the ends say it, low, high: what each end means }. label: what the chart shows, for a screen reader, since the page's lists have the links.
const plot = (x, y, label) => `<figure class="plot"><div class="plot-y">${y.name || "<span></span>"}${way("up", y.high)}<span></span></div>
  <div class="plot-in" role="img" aria-label="${esc(label)}"></div>
  <figcaption class="plot-x">${way("left", x.low)}${way("down", y.low)}${way("right", x.high)}</figcaption>${x.name ? `<div class="plot-name">${x.name}</div>` : ""}</figure>`;

// pts: [{ id, t: team, href, x, y, show: 2 for a logo, 1 for a dark dot, 0 for a faint one, tip: HTML }]. x and y: { lo,
// hi, mid: where the average is, down: true when a smaller number belongs on top }. more(X, Y, W, H): anything else to
// draw. size: a logo's, in pixels.
let was = new Map();
function draw(el, { pts, x, y, more, size = 0 }) {
  const box = el && $(".plot-in", el), W = box ? box.clientWidth : 0, H = box ? box.clientHeight : 0;
  if (!W) return;
  size = size || (W > 560 ? 34 : 26);
  box.style.setProperty("--at", `${size}px`);
  const m = size / 2 + 3, n = (v) => v.toFixed(1);
  const X = (v) => m + clamp((v - x.lo) / (x.hi - x.lo), 0, 1) * (W - 2 * m);
  const Y = (v) => { const p = clamp((v - y.lo) / (y.hi - y.lo), 0, 1); return m + (y.down ? p : 1 - p) * (H - 2 * m); };
  const at = pts.slice().sort((a, b) => a.show - b.show).map((p) => ({ ...p, px: X(p.x), py: Y(p.y) }));
  // a page that's drawn again starts each point from where it was
  const old = document.documentElement.classList.contains("still") && !calm.matches ? was : new Map();
  const place = (p, now) => { const [a, b] = (!now && old.get(p.id)) || [p.px, p.py]; return `translate(${n(a)}px, ${n(b)}px)`; };
  box.innerHTML = `<svg viewBox="0 0 ${W} ${H}" aria-hidden="true"><path class="plot-mid" d="M${n(X(x.mid))} 0V${H}M0 ${n(Y(y.mid))}H${W}"/>${more ? more(X, Y, W, H) : ""}
    ${at.filter((p) => p.show < 2).map((p) => `<circle class="${p.show ? "in" : ""}" data-p="${esc(p.id)}" r="${p.show ? 4 : 3}" style="transform:${place(p)}"/>`).join("")}</svg>
    ${at.filter((p) => p.show === 2).map((p) => `<a class="pt" data-p="${esc(p.id)}" href="${esc(p.href)}" tabindex="-1" aria-hidden="true" style="transform:${place(p)}">${logo(p.t)}</a>`).join("")}`;
  if (old.size) { void box.offsetWidth; const byId = new Map(at.map((p) => [String(p.id), p])); $$("[data-p]", box).forEach((e) => (e.style.transform = place(byId.get(e.dataset.p), true))); }
  was = new Map(at.map((p) => [p.id, [p.px, p.py]]));

  // the closest team to the pointer, with a head start for logos. A mouse shows its numbers and a click opens its page.
  // A first tap shows them, and a second tap opens it.
  let on = null;
  const near = (e) => {
    const b = box.getBoundingClientRect(), far = (p) => Math.hypot(p.px - (e.clientX - b.left), p.py - (e.clientY - b.top)) + (p.show === 2 ? 0 : p.show ? 4 : 9);
    const best = at.reduce((a, p) => { const d = far(p); return d < a[1] ? [p, d] : a; }, [null, size]);
    return best[0];
  };
  const show = (p, e) => {
    if (on !== p) { $$(".on", box).forEach((x) => x.classList.remove("on")); on = p; const x = p && $(`[data-p="${CSS.escape(p.id)}"]`, box); if (x) x.classList.add("on"); }
    if (p) showTip(p.tip, e); else hideTip();
  };
  box.onpointermove = (e) => { if (e.pointerType === "mouse") { const p = near(e); box.style.cursor = p && p.href ? "pointer" : ""; show(p, e); if (p) e.stopPropagation(); } };
  box.onpointerleave = (e) => { if (e.pointerType === "mouse") show(null, e); };
  box.onclick = (e) => {
    if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;   // a new tab, from a logo's own link
    const p = near(e), mouse = e.pointerType === "mouse";
    e.preventDefault();
    if (p && p.href && (mouse || on === p)) { hideTip(); open(p.href); } else show(p, { clientX: e.clientX, clientY: e.clientY, pointerType: mouse ? "mouse" : "touch" });
  };
}
// the ends of an axis: every logo fits, and a dot that's far from everything else stops at the edge
function span(points, key) {
  const xs = points.map((p) => p[key]).sort((a, b) => a - b), top = points.filter((p) => p.show === 2).map((p) => p[key]);
  const lo = Math.min(xs[Math.floor(0.01 * (xs.length - 1))], ...top), hi = Math.max(xs[Math.ceil(0.99 * (xs.length - 1))], ...top), room = 0.03 * (hi - lo || 1);
  return { lo: lo - room, hi: hi + room };
}

export { plot, draw, span };
