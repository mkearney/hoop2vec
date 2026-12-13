// Court pieces shared by the pages that draw on a strip of hardwood: the hoop, the logo's ball, and the one-hoop
// floor row that shows a percentile as how close the ball gets to the rim.

import { esc } from "./util.js";

// a hoop seen from the side, facing right (a mirrored one faces left, in CSS): backboard, rim, and net
const HOOP = `<svg class="hoop" viewBox="0 0 44 48" aria-hidden="true">
  <rect class="bb" x="3" y="4" width="5" height="30" rx="1.5"/><rect class="bb-sq" x="4.6" y="18" width="1.8" height="9" rx=".5"/><path class="arm" d="M8 27.5H12.5"/>
  <path class="net" d="M13 28.5L16.5 44H33.5L37 28.5M16.5 44L22 28.8M22 44L28 28.8M28 44L33 29M15 36.5L20 28.8M18.5 44L13.8 31.5M24.5 44L18 29M30.5 44L23.5 29M35.2 36.5L29 29M15 36.5H35.2"/>
  <ellipse class="rim" cx="25" cy="28.5" rx="12.5" ry="2.2"/></svg>`;
// the logo's basketball (hoop2vec/brand.py), without the brackets, with its seams drawn in black. The fill is the
// logo's gradient (#h2v-ball).
const BALL = `<svg viewBox="-45 -45 90 90" aria-hidden="true"><clipPath id="bb-clip"><circle r="42.8"/></clipPath><circle r="42.8" fill="url(#h2v-ball)"/><path clip-path="url(#bb-clip)" d="M0 -42.8V42.8M-42.6 4.78A46 13.5 0 0 1 42.6 4.78M-35.97 -25.52A16.4 26.3 0 1 1 -35.97 25.52M35.97 -25.52A16.4 26.3 0 1 0 35.97 25.52" fill="none" stroke="#111" stroke-width="4.4"/></svg>`;

// One percentile as a half court: half court on the left, the hoop on the right. p is 0 to 1; at 1 the ball is at
// the rim. right is the text at the end of the row (a stat or a rank); tip is the hover text.
function floorRow(lab, p, right, tip = "") {
  const has = p !== null && p !== undefined && !Number.isNaN(p);
  const pos = has ? 4 + 90 * Math.max(0, Math.min(1, p)) : 0;
  const ball = has ? `<i class="fr-trail" style="width:${pos.toFixed(1)}%"></i><span class="fr-shadow" style="left:${pos.toFixed(1)}%"></span><span class="fr-ball" style="left:${pos.toFixed(1)}%">${BALL}</span>` : "";
  return `<div class="fr-row"${tip ? ` title="${esc(tip)}"` : ""}><span class="fr-lab">${esc(lab)}</span>
    <div class="fr-court"><div class="fr-floor"><i class="mid"></i><i class="arc"></i><i class="paint"></i>${ball}</div><span class="fr-hoop">${HOOP}</span></div>
    <span class="fr-r num">${right}</span></div>`;
}

export { HOOP, BALL, floorRow };
