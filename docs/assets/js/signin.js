// Back from Google (/signin/): opens the account, then goes back to the bracket the reader left.

import { esc } from "./util.js";
import { finish } from "./account.js";

// The page's first script takes Google's answer out of the address before anything else can see it (hoop2vec/site.py).
async function viewSignin() {
  const said = window.FROM_GOOGLE || "";
  window.FROM_GOOGLE = "";
  const { to, failed } = await finish(said);
  if (!failed) { location.replace(to); return new Promise(() => {}); }   // the page is on its way out
  return { title: "Sign in", html: () => `<h1 class="sr">Sign in</h1><div class="none"><p>Signing in didn’t work. Your picks are still saved in this browser.</p><a class="btn" href="${esc(to)}">Go back</a></div>` };
}

export { viewSignin };
