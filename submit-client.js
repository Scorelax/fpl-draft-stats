// Shared by the Boxing Day and Table Predictions pages: the name picker, and
// sending a form to the Google Apps Script receiver (apps-script/Code.gs),
// which hands the answers to GitHub to validate and record.

// The receiver's web app URL (apps-script/README.md). Not a secret.
const SUBMIT_URL = "https://script.google.com/macros/s/AKfycbzFhaXnZaos5GUmdA2f4duyotTNVeaSFprNzNhgNDprT-y0XDZJKaZIn8MtJSHZN5Zl4w/exec";

window.Submit = {
  configured: () => !!SUBMIT_URL,

  /** A name dropdown (everyone who has played before) plus "New player…",
   * which reveals a text box. Goes inside a <label>. */
  namePickerHTML(names) {
    const esc = s => String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
    return `<select id="fName"><option value="">Choose your name…</option>${names.map(n => `<option>${esc(n)}</option>`).join("")}<option value="__new">New player…</option></select>
      <input type="text" id="fNewName" maxlength="30" placeholder="Your name" autocomplete="off" style="display:none;margin-top:8px">`;
  },

  /** Wire the picker: onPick(name) runs when an existing name is chosen.
   * Returns a function giving the chosen name - a typed new name that matches
   * an existing one (ignoring case) becomes that existing spelling. */
  wireNamePicker(names, onPick) {
    const sel = document.getElementById("fName"), box = document.getElementById("fNewName");
    sel.addEventListener("change", () => {
      const isNew = sel.value === "__new";
      box.style.display = isNew ? "" : "none";
      if (isNew) box.focus();
      else if (sel.value) onPick(sel.value);
    });
    return () => {
      if (sel.value !== "__new") return sel.value;
      const typed = box.value.replace(/\s+/g, " ").trim();
      return names.find(n => n.toLowerCase() === typed.toLowerCase()) || typed;
    };
  },

  /** -> {ok: true, player, submitted_at} or {ok: false, error}. A plain string
   * body goes out as text/plain, which keeps this a "simple" request with no
   * CORS preflight - Apps Script can't answer one. */
  async send(tool, player, answers) {
    try {
      const res = await fetch(SUBMIT_URL, { method: "POST", body: JSON.stringify({ tool, player, answers }) });
      return await res.json();
    } catch (err) {
      return { ok: false, error: `Couldn't reach the server (${err.message}). Check your connection and try again.` };
    }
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
};
