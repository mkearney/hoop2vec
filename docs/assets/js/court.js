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

// the logo's ball, from the page's own template (hoop2vec/brand.py), with its seams cut in the card color like the logo
let BALL_SVG = "";
const ball = () => BALL_SVG || (BALL_SVG = art("ball").replace(/class="art [^"]*"/, 'class="art"'));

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
        ${["", "a", "b"].map((k) => `<linearGradient id="fc-trail-r${k}"><stop offset="0" class="t0 ${k}"/><stop offset="1" class="t1 ${k}"/></linearGradient><linearGradient id="fc-trail-l${k}" x1="1" x2="0"><stop offset="0" class="t0 ${k}"/><stop offset="1" class="t1 ${k}"/></linearGradient>`).join("")}</defs>
      <path class="fc-front" d="${C.front}"/><path class="fc-top" d="${C.top}" fill="url(#fc-wood)"/>
      <path class="fc-grain" d="${C.seams}${C.joints}"/><path class="fc-paint" d="${C.pa}${C.pb}"/>
      <path class="fc-lines" d="${C.lines}"/>${trail}</svg>
    <span class="fc-shadow" style="left:${b.left.toFixed(1)}%;top:${b.top.toFixed(1)}%"></span><span class="fc-ball" style="left:${b.left.toFixed(1)}%;top:${b.top.toFixed(1)}%">${ball()}</span></div>`;
}

// One percentile: the ball rolls from the left baseline, all the way to the right one at 100. right is the text at
// the end of the row (a stat or a rank); tip is the hover text.
function floorRow(lab, p, right, tip = "") {
  const has = p !== null && p !== undefined && !Number.isNaN(p);
  const x = 1.5 + 91 * Math.max(0, Math.min(1, has ? p : 0));
  return `<div class="fr-row"${tip ? ` title="${esc(tip)}"` : ""}><span class="fr-lab">${esc(lab)}</span>${has ? strip(0, x) : `<div class="fc"></div>`}<span class="fr-r num">${right}</span></div>`;
}

export { strip, floorRow };
