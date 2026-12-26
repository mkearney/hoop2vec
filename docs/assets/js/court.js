// The court strip: a full hardwood court seen at a low angle, with the logo's ball rolling along it. Player and
// prospect profiles use it for percentiles (the ball rolls from the left baseline, further for a higher number) and
// Matchups uses it for edges (the ball rolls from half court toward the team the edge favors).

import { esc, art } from "./util.js";

// The floor is drawn in a 1000 x 72 box that scales with the row, so the court keeps its shape at any width. The
// playing surface narrows toward the far edge; a darker band below it is the floor's front edge. Court units are
// feet: X along the length (0 to 94), Y across (0 far to 50 near).
const W = 1000, H = 72, FAR = 2, NEAR = 59, EDGE = 68, INSET = 26;
const U = (X) => (X + 4) / 102, V = (Y) => (Y + 3) / 56;
const xy = (X, Y) => {
  const v = V(Y), y = FAR + v * (NEAR - FAR), l = INSET * (1 - v), r = 1000 - l;
  return [+(l + U(X) * (r - l)).toFixed(1), +y.toFixed(1)];
};
const line = (pts) => "M" + pts.map((p) => xy(...p).join(" ")).join("L");
const arc = (cx, cy, r, a0, a1, n = 24) => Array.from({ length: n + 1 }, (_, k) => { const a = a0 + ((a1 - a0) * k) / n; return [cx + r * Math.cos(a), cy + r * Math.sin(a)]; });
// where the ball sits for a spot on the court's length (feet), as percents of the box, at mid-court depth
const ballAt = (X) => { const [x, y] = xy(X, 25); return { left: (100 * x) / W, top: (100 * y) / H }; };

let LINES = null;
function courtLines() {
  if (LINES) return LINES;
  const end = (m) => {   // one end of the court; m mirrors it to the right
    const X = (x) => (m ? 94 - x : x), ang = Math.asin(22 / 23.75);
    return [line([[X(0), 17], [X(19), 17], [X(19), 33], [X(0), 33]]),
      line(arc(19, 25, 6, -Math.PI / 2, Math.PI / 2).map(([x, y]) => [X(x), y])),
      line([[X(0), 3], [X(5.25 + 23.75 * Math.cos(ang)), 3]].concat(arc(5.25, 25, 23.75, -ang, ang).map(([x, y]) => [X(x), y]), [[X(0), 47]])),
    ];
  };
  const paint = (m) => { const X = (x) => (m ? 94 - x : x); return line([[X(0), 17], [X(19), 17], [X(19), 33], [X(0), 33]]) + "Z"; };
  const top = `M${xy(-4, -3).join(" ")}L${xy(98, -3).join(" ")}L${xy(98, 53).join(" ")}L${xy(-4, 53).join(" ")}Z`;
  // plank seams along the length, and staggered butt joints between them
  const P = 56 / 12;   // twelve planks across
  const seams = Array.from({ length: 11 }, (_, i) => line([[-4, -3 + (i + 1) * P], [98, -3 + (i + 1) * P]])).join("");
  const joints = Array.from({ length: 12 }, (_, i) => Array.from({ length: 5 }, (_, j) => {
    const x = ((i * 37 + j * 23 + (i % 3) * 11) % 100) - 3, y = -3 + i * P;
    return x > -3.5 && x < 97.5 ? line([[x, y], [x, y + P]]) : "";
  }).join("")).join("");
  LINES = { top, front: `M0 ${NEAR}H${W}V${EDGE}H0Z`, seams, joints, pa: paint(false), pb: paint(true),
    lines: [line([[0, 0], [94, 0], [94, 50], [0, 50], [0, 0]]), line([[47, 0], [47, 50]]), line(arc(47, 25, 6, 0, 2 * Math.PI, 40)), ...end(false), ...end(true)].join("") };
  return LINES;
}

// the logo's ball, from the page's own template (hoop2vec/brand.py)
const BALL = art("ball");

// A strip of court with the ball rolled from x0 to x1 (feet along the court). cls colors the trail: "" is the ball's
// orange, "a" and "b" are the two Matchups teams.
function strip(x0, x1, cls = "") {
  const C = courtLines(), b = ballAt(x1);
  const trail = Math.abs(x1 - x0) > 1.5 ? (() => {
    const s = x1 > x0 ? 1 : -1, end = x1 - s * 1.2;
    const [ax, ay] = xy(x0, 20.6), [bx, by] = xy(end, 20.6), [cx, cy] = xy(end, 29.4), [dx, dy] = xy(x0, 29.4);
    return `<path class="fc-trail${cls ? " " + cls : ""}" d="M${ax} ${ay}L${bx} ${by}L${cx} ${cy}L${dx} ${dy}Z" fill="url(#fc-trail-${s > 0 ? "r" : "l"}${cls})"/>`;
  })() : "";
  return `<div class="fc"><svg class="fc-floor" viewBox="0 0 ${W} ${H}" aria-hidden="true">
      <defs><linearGradient id="fc-wood" x1="0" y1="0" x2="0" y2="1"><stop offset="0" class="w0"/><stop offset="1" class="w1"/></linearGradient>
        ${["", "a", "b"].map((k) => `<linearGradient id="fc-trail-r${k}"><stop offset="0" class="t0 ${k}"/><stop offset=".5" class="tm ${k}"/><stop offset="1" class="t1 ${k}"/></linearGradient><linearGradient id="fc-trail-l${k}" x1="1" x2="0"><stop offset="0" class="t0 ${k}"/><stop offset=".5" class="tm ${k}"/><stop offset="1" class="t1 ${k}"/></linearGradient>`).join("")}</defs>
      <path class="fc-front" d="${C.front}"/><path class="fc-top" d="${C.top}" fill="url(#fc-wood)"/>
      <path class="fc-grain" d="${C.seams}${C.joints}"/><path class="fc-paint" d="${C.pa}${C.pb}"/>
      <path class="fc-lines" d="${C.lines}"/>${trail}</svg>
    <span class="fc-shadow" style="left:${b.left.toFixed(1)}%;top:${b.top.toFixed(1)}%"></span><span class="fc-ball" style="left:${b.left.toFixed(1)}%;top:${b.top.toFixed(1)}%">${BALL}</span></div>`;
}

// One percentile: the ball rolls from the left baseline, all the way to the right one at 100. right is the text at
// the end of the row (a stat or a rank); tip is the hover text.
function floorRow(lab, p, right, tip = "") {
  const has = p !== null && p !== undefined && !Number.isNaN(p);
  const x = 1.5 + 91 * Math.max(0, Math.min(1, has ? p : 0));
  return `<div class="fr-row"${tip ? ` title="${esc(tip)}"` : ""}><span class="fr-lab">${esc(lab)}</span>${has ? strip(0, x) : `<div class="fc"></div>`}<span class="fr-r num">${right}</span></div>`;
}

// ---------------------------------------------------------------- team shot charts
// Made-shot points (or attempts, mode "fga") by one-foot cell, blurred into a heat map in the team color. Matchups
// and team pages use it. Cells are [x, y, points, attempts].
const HW = 51, HH = 32, SIGMA = 2;   // grid: x 0..50 ft, y -5..26 ft from the basket
const KERNEL = (() => { const k = []; for (let i = -6; i <= 6; i++) k.push(Math.exp(-0.5 * (i / SIGMA) ** 2)); const t = k.reduce((x, y) => x + y); return k.map((v) => v / t); })();
function heatGrid(cells, mode = "pts") {
  const k = mode === "fga" ? 3 : 2;
  let g = new Float64Array(HW * HH), tot = 0;
  for (const c of cells) { const [x, y] = c, p = c[k] || 0; const r = y + 5; if (x >= 0 && x < HW && r >= 0 && r < HH) { g[r * HW + x] += p; tot += p; } }
  const pass = (src, dx, dy) => { const out = new Float64Array(HW * HH);
    for (let r = 0; r < HH; r++) for (let c = 0; c < HW; c++) { let v = 0;
      for (let i = -6; i <= 6; i++) { const rr = r + i * dy, cc = c + i * dx; if (rr >= 0 && rr < HH && cc >= 0 && cc < HW) v += src[rr * HW + cc] * KERNEL[i + 6]; }
      out[r * HW + c] = v; }
    return out; };
  g = pass(pass(g, 1, 0), 0, 1);
  if (tot) for (let i = 0; i < g.length; i++) g[i] /= tot;
  return g;
}
// white pixels whose alpha is the heat; used as a mask over a team-color rect, so it follows the theme
function heatImage(g, top) {
  const cv = document.createElement("canvas"); cv.width = HW; cv.height = HH;
  const cx = cv.getContext("2d"), im = cx.createImageData(HW, HH);
  for (let i = 0; i < g.length; i++) { im.data.set([255, 255, 255, Math.round(255 * 0.92 * Math.min(1, g[i] / top) ** 0.6)], i * 4); }
  cx.putImageData(im, 0, 0);
  return cv.toDataURL();
}
// half court, baseline on top, 10 units to the foot, cut at 31 feet; the image's pixel centers sit on whole feet
function shotCourt(g, top, id, label) {
  return `<svg class="court" viewBox="0 0 500 312" role="img" aria-label="${esc(label)}"><mask id="${id}"><image href="${heatImage(g, top)}" x="-5" y="-2.5" width="${HW * 10}" height="${HH * 10}" preserveAspectRatio="none"/></mask>
    <rect width="500" height="312" class="base"/><rect width="500" height="312" class="tint" mask="url(#${id})"/>
    <g class="lines"><path d="M0 0H500V312H0Z"/><path d="M190 0V190H310V0"/><path d="M190 190A60 60 0 0 0 310 190"/><path d="M33.5 0V98.8A221.5 221.5 0 0 0 466.5 98.8V0"/><path d="M220 40H280"/><circle cx="250" cy="52" r="7.5"/></g></svg>`;
}

// ---------------------------------------------------------------- the whole floor
// The same court from higher up, for the top of a matchup: each team's color on its end, its logo on its half, and the
// ball where the forecast puts it. f: -1 at the left basket, 1 at the right one.
const BIG = { W: 1000, H: 318, FAR: 12, NEAR: 292, EDGE: 312, INSET: 112 }, RIM = 3.6, LANE = 41;
function floor(f, logoA = "", logoB = "") {
  const { W, H, FAR, NEAR, EDGE, INSET } = BIG, u = (X) => (X + RIM) / (94 + 2 * RIM), v = (Y) => (Y + RIM) / (50 + 2 * RIM);
  const at = (X, Y) => { const t = v(Y) ** 1.12, l = INSET * (1 - t), r = W - l; return [+(l + u(X) * (r - l)).toFixed(1), +(FAR + t * (NEAR - FAR)).toFixed(1)]; };
  const path = (pts, z = "") => "M" + pts.map((p) => at(...p).join(" ")).join("L") + z, flip = (pts) => pts.map(([x, y]) => [94 - x, y]);
  const ang = Math.asin(22 / 23.75), key = [[0, 17], [19, 17], [19, 33], [0, 33]], three = [[0, 3], ...arc(5.25, 25, 23.75, -ang, ang, 40), [0, 47]], ft = arc(19, 25, 6, -Math.PI / 2, Math.PI / 2);
  const rim = (m) => { const X = (x) => (m ? 94 - x : x); return path([[X(-RIM), -RIM], [X(47), -RIM], [X(47), 0], [X(0), 0], [X(0), 50], [X(47), 50], [X(47), 50 + RIM], [X(-RIM), 50 + RIM]], "Z"); };
  const wood = path([[0, 0], [94, 0], [94, 50], [0, 50]], "Z"), planks = Array.from({ length: 13 }, (_, i) => path([[0, (i + 1) * 50 / 14], [94, (i + 1) * 50 / 14]])).join("");
  const lines = [path([[0, 0], [94, 0], [94, 50], [0, 50]], "Z"), path([[47, 0], [47, 50]]), path(arc(47, 25, 6, 0, 2 * Math.PI, 48)), ...[key, three, ft].flatMap((x) => [path(x), path(flip(x))])].join("");
  const mark = (src, X) => { if (!src) return ""; const [x0] = at(X - 8, 25), [x1] = at(X + 8, 25), [, t] = at(X, 16.5), [, b] = at(X, 33.5); return `<image href="${src}" x="${x0}" y="${t}" width="${(x1 - x0).toFixed(1)}" height="${(b - t).toFixed(1)}" preserveAspectRatio="none"/>`; };
  const [bx, by] = at(47 + 41.75 * f, LANE), left = (100 * bx) / W, top = (100 * by) / H;
  return `<div class="floor"><svg viewBox="0 0 ${W} ${H}" aria-hidden="true"><defs><linearGradient id="floor-wood" x1="0" y1="0" x2="0" y2="1"><stop offset="0" class="w0"/><stop offset="1" class="w1"/></linearGradient></defs>
    <path class="floor-front" d="M0 ${NEAR}H${W}V${EDGE}H0Z"/><path class="floor-a" d="${rim(false)}"/><path class="floor-b" d="${rim(true)}"/><path class="floor-top" d="${wood}" fill="url(#floor-wood)"/><path class="floor-planks" d="${planks}"/>
    <path class="floor-a" d="${path(key, "Z")}"/><path class="floor-b" d="${path(flip(key), "Z")}"/>${mark(logoA, 33)}${mark(logoB, 61)}<path class="floor-lines" d="${lines}"/></svg>
    <span class="floor-shadow" style="left:${left.toFixed(1)}%;top:${top.toFixed(1)}%"></span><span class="floor-ball" style="left:${left.toFixed(1)}%;top:${top.toFixed(1)}%">${BALL}</span></div>`;
}

export { strip, floor, floorRow, heatGrid, shotCourt };
