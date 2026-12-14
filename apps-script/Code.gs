/**
 * Receives submissions from the Boxing Day and Table Predictions pages and
 * hands them to GitHub, which validates and records them (the repo's
 * .github/workflows/submissions.yml). Deployed as a Google Apps Script web
 * app - see apps-script/README.md for the one-time setup.
 *
 * Players sign in with Google on the page. The first time an account submits,
 * it's linked to the player name it chose; from then on that account always
 * submits as that name, and no other account can.
 *
 * A Google sign-in only lasts an hour, so every answer also hands the page a
 * session: the email and an expiry, signed with SESSION_SECRET. The page keeps
 * it and sends it instead of a Google sign-in, so players stay signed in on
 * their phones. Each use renews it for another SESSION_DAYS.
 *
 * Script properties (Project Settings -> Script properties):
 *   GITHUB_TOKEN       fine-grained token, repo Scorelax/fpl-draft-stats only,
 *                      permission "Contents: Read and write"  (secret)
 *   GOOGLE_CLIENT_ID   the OAuth client ID the pages sign in with (not secret)
 *   USER_<email>       = player name, one per linked account. Written by this
 *                      script; edit or delete one to fix a wrong link.
 *   SESSION_SECRET     signs the sessions. Created by this script; delete it to
 *                      sign everyone out.  (secret)
 *
 * POST, body sent as text/plain (a "simple" request with no CORS preflight):
 *   {action: "whoami", credential|session}       <- {ok, email, player|null, taken: [names], session}
 *   {tool, credential|session, player, answers}  <- {ok, player, submitted_at, session}
 *   failures                               <- {ok: false, error, reauth?}
 */
const REPO = "Scorelax/fpl-draft-stats";
const SESSION_DAYS = 180;
const EVENT_BY_TOOL = {
  "boxing-day": "boxing-day-submission",
  "table-predictions": "table-prediction-submission",
};

function doGet() {
  return json_({ ok: true, service: "Draftligaen submissions" });
}

function doPost(e) {
  try {
    const body = JSON.parse((e && e.postData && e.postData.contents) || "{}");
    const props = PropertiesService.getScriptProperties();
    const email = body.session ? checkSession_(body.session, props) : verifyGoogle_(body.credential, props);
    const key = "USER_" + email;
    const session = newSession_(email, props);   // renewed on every use

    if (body.action === "whoami") {
      return json_({ ok: true, email: email, player: props.getProperty(key), taken: takenNames_(props), session: session });
    }

    const event = EVENT_BY_TOOL[body.tool];
    if (!event) fail_("Unknown form.");
    if (!body.answers || typeof body.answers !== "object") fail_("No answers in the submission.");

    // one at a time, so two new accounts can't claim the same name at once
    const lock = LockService.getScriptLock();
    lock.waitLock(20000);
    try {
      let player = props.getProperty(key);
      const isNew = !player;
      if (isNew) {
        player = String(body.player || "").replace(/\s+/g, " ").trim();
        if (!player || player.length > 30 || /[;<>"]/.test(player)) fail_("Please choose or enter a name (up to 30 characters).");
        const clash = takenNames_(props).find(n => n.toLowerCase() === player.toLowerCase());
        if (clash) fail_('"' + clash + '" is already linked to another Google account. If that\'s wrong, ask the admin to fix it.');
      }

      const submittedAt = new Date().toISOString();
      const token = props.getProperty("GITHUB_TOKEN");
      if (!token) fail_("The receiver isn't set up yet (no GITHUB_TOKEN).");
      const res = UrlFetchApp.fetch("https://api.github.com/repos/" + REPO + "/dispatches", {
        method: "post",
        contentType: "application/json",
        headers: { Authorization: "Bearer " + token, Accept: "application/vnd.github+json" },
        payload: JSON.stringify({
          event_type: event,
          client_payload: { player: player, submitted_at: submittedAt, answers: body.answers },
        }),
        muteHttpExceptions: true,
      });
      if (res.getResponseCode() !== 204) {
        console.error("GitHub dispatch failed", res.getResponseCode(), res.getContentText());
        fail_("Couldn't save right now (GitHub answered " + res.getResponseCode() + "). Try again in a minute.");
      }
      if (isNew) props.setProperty(key, player);
      return json_({ ok: true, player: player, submitted_at: submittedAt, session: session });
    } finally {
      lock.releaseLock();
    }
  } catch (err) {
    if (err.user) return json_({ ok: false, error: err.message, reauth: !!err.reauth });
    console.error(err);
    return json_({ ok: false, error: "Something went wrong: " + err });
  }
}

/** Checks a Google ID token with Google and returns its verified email (lowercase). */
function verifyGoogle_(credential, props) {
  const clientId = props.getProperty("GOOGLE_CLIENT_ID");
  if (!clientId) fail_("Google sign-in isn't set up yet (no GOOGLE_CLIENT_ID).");
  if (!credential) fail_("Please sign in with Google first.", true);
  const res = UrlFetchApp.fetch("https://oauth2.googleapis.com/tokeninfo?id_token=" + encodeURIComponent(credential),
    { muteHttpExceptions: true });
  if (res.getResponseCode() !== 200) fail_("Your Google sign-in has expired. Sign in again.", true);
  const t = JSON.parse(res.getContentText());
  if (t.aud !== clientId) fail_("That sign-in was meant for a different site.", true);
  if (t.iss !== "accounts.google.com" && t.iss !== "https://accounts.google.com") fail_("That sign-in didn't come from Google.", true);
  if (Number(t.exp) * 1000 < Date.now()) fail_("Your Google sign-in has expired. Sign in again.", true);
  if (!t.email || String(t.email_verified) !== "true") fail_("Your Google account has no verified email address.");
  return String(t.email).toLowerCase();
}

function newSession_(email, props) {
  const payload = Utilities.base64EncodeWebSafe(JSON.stringify({ e: email, x: Date.now() + SESSION_DAYS * 864e5 }), Utilities.Charset.UTF_8);
  return payload + "." + sign_(payload, props);
}

/** Checks a session from newSession_ and returns its email. */
function checkSession_(token, props) {
  const parts = String(token).split(".");
  if (parts.length !== 2 || sign_(parts[0], props) !== parts[1]) fail_("Please sign in with Google again.", true);
  let s;
  try { s = JSON.parse(Utilities.newBlob(Utilities.base64DecodeWebSafe(parts[0])).getDataAsString("UTF-8")); }
  catch (err) { fail_("Please sign in with Google again.", true); }
  if (!s.e || !(s.x > Date.now())) fail_("Your sign-in has expired. Sign in with Google again.", true);
  return String(s.e);
}

function sign_(payload, props) {
  return Utilities.base64EncodeWebSafe(Utilities.computeHmacSha256Signature(payload, sessionSecret_(props)));
}

function sessionSecret_(props) {
  let secret = props.getProperty("SESSION_SECRET");
  if (secret) return secret;
  const lock = LockService.getScriptLock();
  lock.waitLock(20000);
  try {
    secret = props.getProperty("SESSION_SECRET");   // someone else may have just made it
    if (!secret) {
      secret = Utilities.getUuid() + Utilities.getUuid();
      props.setProperty("SESSION_SECRET", secret);
    }
    return secret;
  } finally {
    lock.releaseLock();
  }
}

function takenNames_(props) {
  const all = props.getProperties();
  return Object.keys(all).filter(k => k.indexOf("USER_") === 0).map(k => all[k]);
}

function fail_(message, reauth) {
  const err = new Error(message);
  err.user = true;
  err.reauth = !!reauth;
  throw err;
}

function json_(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj)).setMimeType(ContentService.MimeType.JSON);
}
