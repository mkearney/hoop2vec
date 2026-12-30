// Privacy (/privacy/). The words are in the page as built (hoop2vec/site.py), so they're there without JavaScript too.

import { $ } from "./util.js";
import { grab } from "./data.js";
import { title } from "./parts.js";

async function viewPrivacy() {
  const r = await grab("/privacy/");
  if (!r.ok) throw new Error(`privacy: HTTP ${r.status}`);
  const words = $(".privacy", new DOMParser().parseFromString(await r.text(), "text/html"));
  return { title: "Privacy", html: () => `${title("Privacy")}<div class="prose" style="padding-top:16px">${words.innerHTML}</div>` };
}

export { viewPrivacy };
