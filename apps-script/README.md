# Submission receiver (Google Apps Script)

The Boxing Day and Table Predictions pages have their forms built in. GitHub Pages can only serve files, so something else has to receive a submission and write it to this repo, holding a GitHub token the public page must never see. That's this script. It runs free on a Google account.

```
page form --POST--> Apps Script (checks the player's code) --repository_dispatch--> GitHub Actions
          <--{ok}--                                          .github/workflows/submissions.yml
                                                             validates + commits submissions.csv
```

- Friends need no account: each picks their name and types the personal code they were given.
- `Code.gs` contains no secrets, which is why it can sit in this public repo. The token and the codes are script properties, set in the Apps Script editor.
- Validation happens on the page (instant feedback) and again on GitHub (authoritative): `boxing-day/scripts/process_submission.py` and `table-predictions/scripts/process_submission.py`. A submission that fails the GitHub check fails the workflow run, and GitHub emails the repo owner.

## One-time setup (about 10 minutes)

1. **GitHub token.** Go to GitHub → Settings → Developer settings → Fine-grained tokens → *Generate new token*.
   - Repository access: *Only select repositories* → `Scorelax/fpl-draft-stats`.
   - Permissions → Repository permissions → **Contents: Read and write**. Nothing else.
   - Pick an expiry. When it runs out, submissions fail with "GitHub answered 401" until you put a new token in step 4.
2. **Script.** Go to https://script.google.com → *New project*. Replace everything in `Code.gs` with this folder's `Code.gs`, then rename the project, e.g. "Draftligaen submissions".
3. **Deploy.** Click *Deploy* → *New deployment*. For type, choose *Web app*, then set:
   - Execute as: **Me**
   - Who has access: **Anyone**

   Click *Deploy*, authorize it with your Google account, and copy the **Web app URL** (`https://script.google.com/macros/s/…/exec`).
4. **Secrets.** In the editor, open *Project Settings* (gear icon) → *Script properties* → add:
   - `GITHUB_TOKEN` = the token from step 1
   - `CODE_<name>` = that player's code, one per player, e.g. `CODE_Kriss` = `K7P2XM`. The part after `CODE_` is exactly the name shown in the form's name picker and recorded with their answers, so use the same spelling as previous seasons.
5. **Switch the pages on.** Put the Web app URL in `SUBMIT_URL` at the top of `submit-client.js` (repo root), then commit and push.

## Day to day

- **New player:** add a `CODE_<name>` property. No redeploy is needed, because properties are read on every request.
- **Changing someone's code:** edit the property.
- **Changing `Code.gs`:** paste the new version, then *Deploy* → *Manage deployments* → edit (pencil) → Version: *New version* → *Deploy*. This keeps the same URL. A *New deployment* would get a new URL instead.
- **A submission didn't show up:** check the repo's Actions tab for the "Record a submission" run. Its log says why it was rejected.
