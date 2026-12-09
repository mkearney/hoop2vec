// The hover and tap tooltip that charts and tables share.

import { $, clamp } from "./util.js";

const tip = $("#tooltip");
function showTip(html, ev) {
  tip.innerHTML = html; tip.classList.add("show");
  const w = tip.offsetWidth, h = tip.offsetHeight;
  if (ev.pointerType === "touch" || ev.pointerType === "pen") {
    // a finger covers the spot it touches, so center the tip above it, clear of the fingertip, and drop it below
    // only when there's no room on top
    const above = ev.clientY - h - 44;
    tip.style.left = clamp(ev.clientX - w / 2, 8, innerWidth - w - 8) + "px";
    tip.style.top = (above >= 8 ? above : Math.min(ev.clientY + 44, innerHeight - h - 8)) + "px";
    return;
  }
  tip.style.left = Math.min(ev.clientX + 14, innerWidth - w - 8) + "px";
  tip.style.top = Math.min(ev.clientY + 14, innerHeight - h - 8) + "px";
}
const hideTip = () => tip.classList.remove("show");

export { showTip, hideTip };
