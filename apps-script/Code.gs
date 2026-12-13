/**
 * Receives submissions from the Boxing Day and Table Predictions pages and
 * hands them to GitHub, which validates and records them (the repo's
 * .github/workflows/submissions.yml). Deployed as a Google Apps Script web
 * app - see apps-script/README.md for the one-time setup.
 *
 * Its only job is holding the GitHub token the public pages must never see.
 * That token is the one secret, a script property (Project Settings ->
 * Script properties):
 *   GITHUB_TOKEN   fine-grained token, repo Scorelax/fpl-draft-stats only,
 *                  permission "Contents: Read and write"
 *
 * There is no login: a player picks or types their name on the page. Every
 * submission is a commit in the repo, so a mistaken or mischievous one can
 * be seen and undone.
 *
 * POST {tool, player, answers}   (body sent as text/plain, so the browser
 *      makes a simple request with no CORS preflight)
 *   <- {ok: true, player, submitted_at} or {ok: false, error}
 */
const REPO = "Scorelax/fpl-draft-stats";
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
    const event = EVENT_BY_TOOL[body.tool];
    if (!event) return json_({ ok: false, error: "Unknown form." });

    const player = String(body.player || "").replace(/\s+/g, " ").trim();
    if (!player || player.length > 30 || /[;<>"]/.test(player)) {
      return json_({ ok: false, error: "Please enter a name (up to 30 characters)." });
    }
    if (!body.answers || typeof body.answers !== "object") {
      return json_({ ok: false, error: "No answers in the submission." });
    }

    const submittedAt = new Date().toISOString();
    const token = PropertiesService.getScriptProperties().getProperty("GITHUB_TOKEN");
    if (!token) return json_({ ok: false, error: "The receiver isn't set up yet (no GITHUB_TOKEN)." });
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

function json_(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj)).setMimeType(ContentService.MimeType.JSON);
}
