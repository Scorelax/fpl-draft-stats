/**
 * Receives submissions from the Boxing Day and Table Predictions pages and
 * hands them to GitHub, which validates and records them (the repo's
 * .github/workflows/submissions.yml). Deployed as a Google Apps Script web
 * app - see apps-script/README.md for the one-time setup.
 *
 * No secrets live in this file. They are script properties
 * (Project Settings -> Script properties):
 *   GITHUB_TOKEN   fine-grained token, repo Scorelax/fpl-draft-stats only,
 *                  permission "Contents: Read and write"
 *   CODE_<name>    one per player, e.g. CODE_Kriss = K7P2XM - the name is
 *                  what shows on the site, the value is that player's code
 *
 * GET  -> {players: [names]}                    (fills the pages' name picker)
 * POST -> {tool, player, code, answers}         (body sent as text/plain, so
 *         the browser makes a simple request with no CORS preflight)
 *      <- {ok: true, player, submitted_at} or {ok: false, error}
 */
const REPO = "Scorelax/fpl-draft-stats";
const EVENT_BY_TOOL = {
  "boxing-day": "boxing-day-submission",
  "table-predictions": "table-prediction-submission",
};

function doGet() {
  return json_({ players: Object.keys(codes_()).sort() });
}

function doPost(e) {
  try {
    const body = JSON.parse((e && e.postData && e.postData.contents) || "{}");
    const event = EVENT_BY_TOOL[body.tool];
    if (!event) return json_({ ok: false, error: "Unknown form." });

    const codes = codes_();
    const player = String(body.player || "");
    const code = String(body.code || "").trim().toUpperCase();
    if (!codes[player] || code !== codes[player].trim().toUpperCase()) {
      // a short pause makes guessing codes impractically slow
      Utilities.sleep(1500);
      return json_({ ok: false, error: "Wrong name or code." });
    }
    if (!body.answers || typeof body.answers !== "object") {
      return json_({ ok: false, error: "No answers in the submission." });
    }

    const submittedAt = new Date().toISOString();
    const token = PropertiesService.getScriptProperties().getProperty("GITHUB_TOKEN");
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
      return json_({ ok: false, error: "Couldn't save right now (GitHub answered " + res.getResponseCode() + "). Try again in a minute." });
    }
    return json_({ ok: true, player: player, submitted_at: submittedAt });
  } catch (err) {
    console.error(err);
    return json_({ ok: false, error: "Something went wrong: " + err });
  }
}

/** {name: code} from the CODE_<name> script properties. */
function codes_() {
  const props = PropertiesService.getScriptProperties().getProperties();
  const out = {};
  Object.keys(props).forEach(function (k) {
    if (k.indexOf("CODE_") === 0 && props[k]) out[k.slice(5)] = props[k];
  });
  return out;
}

function json_(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj)).setMimeType(ContentService.MimeType.JSON);
}
