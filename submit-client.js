// Shared by the Boxing Day and Table Predictions pages: sends a form to the
// Google Apps Script receiver (apps-script/Code.gs), which checks the player's
// code and hands the answers to GitHub to validate and record.

// The receiver's web app URL - set once after deploying it (apps-script/README.md).
// Not a secret: the script only accepts submissions with a valid player code.
const SUBMIT_URL = "";

window.Submit = {
  configured: () => !!SUBMIT_URL,

  /** Player names that have a code, for the name picker. */
  async players() {
    const res = await fetch(SUBMIT_URL);
    return (await res.json()).players || [];
  },

  /** -> {ok: true, player, submitted_at} or {ok: false, error}. A plain string
   * body goes out as text/plain, which keeps this a "simple" request with no
   * CORS preflight - Apps Script can't answer one. */
  async send(tool, player, code, answers) {
    try {
      const res = await fetch(SUBMIT_URL, { method: "POST", body: JSON.stringify({ tool, player, code, answers }) });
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
