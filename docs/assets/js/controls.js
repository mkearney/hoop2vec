// Form controls: segmented buttons and the type-to-search team picker.

import { $, $$, esc } from "./util.js";
import { logo } from "./colors.js";
import { TEAMS } from "./data.js";

// opts: [value, label, hover text (optional)]
const seg = (id, opts, cur) => `<div class="seg" id="${id}" role="group">${opts.map(([v, l, t]) => `<button data-v="${v}" class="${v === cur ? "on" : ""}"${t ? ` title="${esc(t)}"` : ""}>${esc(l)}</button>`).join("")}</div>`;
function onSeg(id, fn) {
  $("#" + id).addEventListener("click", (e) => {
    const b = e.target.closest("button"); if (!b) return;
    $$(`#${id} button`).forEach((x) => x.classList.toggle("on", x === b)); fn(b.dataset.v);
  });
}
function combo(el, names, value, onPick) {
  el.innerHTML = `<div class="combo"><input type="text" placeholder="Type a team…" value="${esc(value)}" aria-label="Team"><div class="list" role="listbox"></div></div>`;
  const inp = $("input", el), list = $(".list", el);
  let act = -1, cur = value;
  const render = () => {
    const q = inp.value.trim().toLowerCase();
    const ts = names.filter((n) => !q || n.toLowerCase().includes(q) || (TEAMS[n].location || "").toLowerCase().includes(q)).slice(0, 40);
    list.innerHTML = ts.map((n, i) => `<div class="opt ${i === act ? "act" : ""}" data-n="${esc(n)}" role="option">${logo(TEAMS[n])}${esc(n)} <span class="faint small">#${TEAMS[n].rank}</span></div>`).join("");
    list.classList.add("open");
  };
  // Fill the box with the picked name. A rejected pick (the other side's team) shows the current team again.
  const pick = (n) => { if (onPick(n) !== false) cur = n; inp.value = cur; list.classList.remove("open"); inp.blur(); };
  inp.addEventListener("focus", () => { inp.select(); act = -1; render(); });
  inp.addEventListener("input", () => { act = 0; render(); });
  inp.addEventListener("keydown", (e) => {
    const opts = $$(".opt", list);
    if (e.key === "ArrowDown") { act = Math.min(opts.length - 1, act + 1); render(); e.preventDefault(); }
    else if (e.key === "ArrowUp") { act = Math.max(0, act - 1); render(); e.preventDefault(); }
    else if (e.key === "Enter" && opts[Math.max(0, act)]) pick(opts[Math.max(0, act)].dataset.n);
    else if (e.key === "Escape") inp.blur();
  });
  // Leaving the box without picking puts the current team's name back.
  inp.addEventListener("blur", () => setTimeout(() => { list.classList.remove("open"); inp.value = cur; }, 150));
  list.addEventListener("mousedown", (e) => { const o = e.target.closest(".opt"); if (o) { e.preventDefault(); pick(o.dataset.n); } });
}

export { seg, onSeg, combo };
