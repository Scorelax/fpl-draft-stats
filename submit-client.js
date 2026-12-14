// Shared by the Boxing Day and Table Predictions pages: "Sign in with Google",
// the player's name, and sending a form to the Google Apps Script receiver
// (apps-script/Code.gs), which hands the answers to GitHub to validate and record.
//
// A Google account is linked to a player name the first time it submits. After
// that, signing in is enough: the page knows who you are on any device, and
// nobody else can submit under that name.

// The receiver's web app URL (apps-script/README.md). Not a secret.
const SUBMIT_URL = "https://script.google.com/macros/s/AKfycbzFhaXnZaos5GUmdA2f4duyotTNVeaSFprNzNhgNDprT-y0XDZJKaZIn8MtJSHZN5Zl4w/exec";
// The OAuth client ID for "Sign in with Google" (apps-script/README.md). Not a secret.
const GOOGLE_CLIENT_ID = "1062107052409-l5ndlrmt99i3qamh6aihkse2eq1p9eth.apps.googleusercontent.com";
const GSI_SRC = "https://accounts.google.com/gsi/client";

(() => {
  const esc = s => String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const $ = id => document.getElementById(id);
  const tokenExpiry = t => { try { return JSON.parse(atob(t.split(".")[1].replace(/-/g, "+").replace(/_/g, "/"))).exp * 1000; } catch { return 0; } };
  let credential = null;   // Google ID token, valid about an hour
  let me = null;           // {email, player, taken} from the receiver
  let names = [], onName = () => {}, lastName = null;

  async function post(body) {
    // a plain string body goes out as text/plain, which keeps this a "simple"
    // request with no CORS preflight - Apps Script can't answer one
    try {
      const res = await fetch(SUBMIT_URL, { method: "POST", body: JSON.stringify(body) });
      return await res.json();
    } catch (err) {
      return { ok: false, error: `Couldn't reach the server (${err.message}). Check your connection and try again.` };
    }
  }

  function signedOut(msg) {
    credential = null; me = null;
    $("pSignin").style.display = ""; $("pPick").style.display = "none"; $("pWho").innerHTML = "";
    $("pMsg").innerHTML = msg || "";
  }

  // "Kriss / kriss@gmail.com · Sign out", or just the second line while no name is linked yet
  function showWho() {
    $("pWho").innerHTML = (me.player ? `<div class="pname">${esc(me.player)}</div>` : "")
      + `<div class="hint" style="margin-top:6px">${esc(me.email)} · <a href="#" id="pOut">Sign out</a></div>`;
    $("pOut").addEventListener("click", e => {
      e.preventDefault();
      google.accounts.id.disableAutoSelect();
      lastName = null;
      signedOut();
    });
  }

  function nameChosen(name) {
    if (name && name !== lastName) { lastName = name; onName(name); }
  }

  async function onCredential(resp) {
    credential = resp.credential;
    $("pMsg").textContent = "Signing in…";
    const r = await post({ action: "whoami", credential });
    if (!r.ok) return signedOut(`<b>Couldn't sign in:</b> ${esc(r.error)}`);
    me = r;
    $("pSignin").style.display = "none"; $("pMsg").innerHTML = "";
    if (r.player) {
      $("pPick").style.display = "none";
      nameChosen(r.player);
    } else {
      // first time with this account: pick a name - it's linked on the first submission.
      // Names already linked to another account are left out of the list.
      const taken = new Set(r.taken.map(n => n.toLowerCase()));
      const keep = $("fName").value;
      $("fName").innerHTML = `<option value="">Choose your name…</option>`
        + names.filter(n => !taken.has(n.toLowerCase())).map(n => `<option>${esc(n)}</option>`).join("")
        + `<option value="__new">New player…</option>`;
      if (keep && !taken.has(keep.toLowerCase())) $("fName").value = keep;   // signing in again mid-form
      $("pPick").style.display = "";
    }
    showWho();
  }

  function chosenName() {
    if (!me) return "";
    if (me.player) return me.player;
    if ($("fName").value !== "__new") return $("fName").value;
    const typed = $("fNewName").value.replace(/\s+/g, " ").trim();
    return names.find(n => n.toLowerCase() === typed.toLowerCase()) || typed;
  }

  window.Submit = {
    configured: () => !!(SUBMIT_URL && GOOGLE_CLIENT_ID),
    signedIn: () => !!me,

    /** The "Player" block: a Google sign-in button, then the linked name (or a
     * name picker the first time). */
    playerHTML() {
      return `<div id="pSignin"><div id="pGsi"></div></div>
        <div id="pMsg" class="det"></div>
        <div id="pPick" style="display:none">
          <select id="fName"></select>
          <input type="text" id="fNewName" maxlength="30" placeholder="Your name" autocomplete="off" style="display:none;margin-top:8px">
        </div>
        <div id="pWho"></div>`;
    },

    /** Wire the block. knownNames: everyone who has played before. onPick(name)
     * runs once the player's name is known (linked, or picked from the list).
     * Returns a function giving the chosen name ("" until there is one). */
    mountPlayer(knownNames, onPick) {
      names = knownNames; onName = onPick;
      $("fName").addEventListener("change", () => {
        const isNew = $("fName").value === "__new";
        $("fNewName").style.display = isNew ? "" : "none";
        if (isNew) $("fNewName").focus();
        else nameChosen($("fName").value);
      });
      if (!this.configured()) {
        $("pMsg").textContent = "Sign-in isn't switched on yet, so the form can't be sent.";
        return chosenName;
      }
      const start = () => {
        google.accounts.id.initialize({ client_id: GOOGLE_CLIENT_ID, callback: onCredential, auto_select: true,
          cancel_on_tap_outside: false, use_fedcm_for_prompt: true });
        google.accounts.id.renderButton($("pGsi"), { theme: "filled_black", size: "large", shape: "pill", text: "signin_with" });
        google.accounts.id.prompt();   // signs returning players straight back in
      };
      if (window.google && google.accounts) start();
      else {
        const s = document.createElement("script");
        s.src = GSI_SRC; s.async = true; s.onload = start;
        s.onerror = () => { $("pMsg").textContent = "Couldn't load Google sign-in. Check your connection and reload the page."; };
        document.head.appendChild(s);
      }
      return chosenName;
    },

    /** -> {ok: true, player, submitted_at} or {ok: false, error}. */
    async send(tool, player, answers) {
      const expired = () => {
        signedOut(); google.accounts.id.prompt();
        return { ok: false, error: "Your Google sign-in has expired. Sign in again above, then press Submit (nothing you filled in is lost)." };
      };
      if (!credential || tokenExpiry(credential) < Date.now() + 30000) return expired();
      const r = await post({ tool, credential, player, answers });
      if (!r.ok && r.reauth) return expired();
      if (r.ok && me && !me.player) {
        // now linked: show the name instead of the picker from here on
        me.player = r.player; lastName = r.player;
        $("pPick").style.display = "none";
        showWho();
      }
      return r;
    },

    /** Re-fetch a data file until check(text) is true - recording and
     * publishing a submission usually takes 1-2 minutes. Resolves true/false. */
    async waitFor(path, check, { every = 15000, timeout = 300000 } = {}) {
      const until = Date.now() + timeout;
      while (Date.now() < until) {
        await new Promise(r => setTimeout(r, every));
        try {
          const res = await fetch(`${path}?t=${Date.now()}`, { cache: "no-store" });
          if (res.ok && check(await res.text())) return true;
        } catch (err) { /* keep trying */ }
      }
      return false;
    },

    // ---- showing a submission straight away ----
    // GitHub takes a minute or two to record and publish a submission. Meanwhile
    // this browser keeps the new rows (localStorage) and lays them over the
    // published data file, so the page shows them at once. Once the file has
    // them, the copy is dropped; if it never gets them, the player is told.

    /** After a successful send: remember the new rows and reload the page.
     * rows: what GitHub will write to the data file, as objects keyed by column. */
    saved(tool, { season, player, submitted_at, rows }) {
      try {
        localStorage.setItem(PENDING_KEY + tool, JSON.stringify({ season, player, submitted_at, rows, at: Date.now() }));
        sessionStorage.setItem(JUST_KEY + tool, "1");
      } catch (err) { /* private mode etc.: the page just shows it once GitHub has it */ }
      if ("scrollRestoration" in history) history.scrollRestoration = "manual";
      location.reload();
    },

    /** The data file's rows with this browser's not-yet-published submission
     * replacing that player's rows for the season. */
    withPending(tool, rows) {
      const p = readPending(tool);
      if (!p) return rows;
      const mine = r => r.season === p.season && r.player_name === p.player;
      if (rows.some(r => mine(r) && r.submitted_at >= p.submitted_at)) { dropPending(tool); return rows; }
      if (Date.now() - p.at > PENDING_MAX) { dropPending(tool); lost[tool] = p; return rows; }
      waiting[tool] = p;
      return rows.filter(r => !mine(r)).concat(p.rows);
    },

    /** Call once the page has rendered: confirms a fresh submission, and keeps
     * checking the data file until GitHub has published it. */
    settle(tool, path) {
      let just = false;
      try { just = sessionStorage.getItem(JUST_KEY + tool) === "1"; sessionStorage.removeItem(JUST_KEY + tool); } catch (err) {}
      if (just) { window.scrollTo(0, 0); toast("✓ Submitted"); }
      if ("scrollRestoration" in history) history.scrollRestoration = "auto";
      if (lost[tool]) {
        const when = new Date(lost[tool].submitted_at).toLocaleString("en-GB", { timeZone: "Europe/Oslo", hour: "2-digit", minute: "2-digit" });
        toast(`Your submission from ${when} didn't get saved. Please submit again.`, true);
      }
      const p = waiting[tool];
      if (!p) return;
      const left = Math.max(PENDING_MAX - (Date.now() - p.at), 10000);
      this.waitFor(path, text => text.includes(`,${p.submitted_at},`), { every: 10000, timeout: left })
        .then(ok => { if (ok) dropPending(tool); else location.reload(); });
    },
  };

  const PENDING_KEY = "pending-submission:", JUST_KEY = "just-submitted:", PENDING_MAX = 10 * 60 * 1000;
  const lost = {}, waiting = {};
  function readPending(tool) {
    try { return JSON.parse(localStorage.getItem(PENDING_KEY + tool) || "null"); } catch (err) { return null; }
  }
  function dropPending(tool) {
    try { localStorage.removeItem(PENDING_KEY + tool); } catch (err) {}
  }
  function toast(text, warn) {
    const el = document.createElement("div");
    el.textContent = text;
    el.style.cssText = "position:fixed;left:50%;bottom:24px;transform:translateX(-50%);z-index:200;max-width:calc(100% - 32px);"
      + "background:#2c1945;color:#f4ecfa;border:1px solid " + (warn ? "rgba(255,201,77,.6)" : "rgba(72,230,194,.6)") + ";"
      + "border-radius:12px;padding:12px 18px;font:600 14px Inter,system-ui,sans-serif;box-shadow:0 12px 40px rgba(0,0,0,.5);"
      + "transition:opacity .4s;cursor:pointer";
    el.addEventListener("click", () => el.remove());
    document.body.appendChild(el);
    if (!warn) setTimeout(() => { el.style.opacity = "0"; setTimeout(() => el.remove(), 500); }, 3000);
  }
})();
