# Submission receiver (Google Apps Script)

The Boxing Day and Table Predictions pages have their forms built in. GitHub Pages can only serve files, so something else has to receive a submission and write it to this repo, holding a GitHub token the public page must never see. That's this script. It runs free on a Google account.

```
page form --POST--> Apps Script                --repository_dispatch--> GitHub Actions
          <--{ok}--  checks the Google sign-in,                        .github/workflows/submissions.yml
                     holds the GitHub token                            validates + commits submissions.csv
```

- **Players sign in with Google.** The first time an account submits, it's linked to the name it chose (from everyone who has played before and isn't linked yet, or "New player…"). Names already linked to an account don't appear in the list. After that, signing in is enough: the name fills in by itself on any device, and no other account can submit under it. The link is kept in the script, not in the browser, so clearing cookies or switching phones doesn't lose it.
- **Players stay signed in.** Signing in with Google gets a session from the script, kept in the browser for 180 days and renewed on every visit, so a returning player is signed in straight away without asking Google (whose own automatic sign-in is unreliable on phones). Sessions are signed with `SESSION_SECRET`, which the script creates itself.
- **Who's linked to whom** is listed under the script's *Script properties* as `USER_<email>` = name. Email addresses never go to GitHub; only the player name does.
- `Code.gs` contains no secrets, which is why it can sit in this public repo. The one secret, the GitHub token, is a script property.
- Validation happens on the page (instant feedback) and again on GitHub (authoritative): `boxing-day/scripts/process_submission.py` and `table-predictions/scripts/process_submission.py`. A submission that fails the GitHub check fails the workflow run, and GitHub emails the repo owner.

## One-time setup

### 1. GitHub token
GitHub → Settings → Developer settings → Fine-grained tokens → *Generate new token*.
- Repository access: *Only select repositories* → `Scorelax/fpl-draft-stats`.
- Permissions → Repository permissions → **Contents: Read and write**. Nothing else.
- Pick an expiry. When it runs out, submissions fail with "GitHub answered 401" until you put a new token in the script properties.

This is the only token. It belongs to the script, not to any player.

### 2. "Sign in with Google" client ID (Google Cloud, free)
1. Open https://console.cloud.google.com → project picker at the top → *New project*. Name it, e.g. "Draftligaen", then *Create* and make sure it's selected.
2. Search for **Google Auth Platform** and open it → *Get started*:
   - App name: "Draftligaen". User support email: yours.
   - Audience: **External**.
   - Contact email: yours. Agree, then *Create*.
3. *Audience* → **Publish app** → confirm, so the status says *In production*. Without this, only test users you list can sign in. The pages only ask for name and email, so Google doesn't need to review anything.
4. *Clients* → *Create client*:
   - Application type: **Web application**. Name: anything.
   - Authorized JavaScript origins → *Add URI* → `https://scorelax.github.io` (exactly that, with no path or trailing slash).
   - *Create*, then copy the **Client ID** (`….apps.googleusercontent.com`). It isn't secret.

New origins can take a few minutes to start working.

### 3. The script
1. https://script.google.com → *New project*. Replace everything in `Code.gs` with this folder's `Code.gs`, and rename the project, e.g. "Draftligaen submissions".
2. *Project Settings* (gear icon) → *Script properties* → add:
   - `GITHUB_TOKEN` = the token from step 1
   - `GOOGLE_CLIENT_ID` = the Client ID from step 2
3. *Deploy* → *New deployment* → type *Web app*, with:
   - Execute as: **Me**
   - Who has access: **Anyone**

   Click *Deploy*, authorize it, and copy the **Web app URL** (`https://script.google.com/macros/s/…/exec`).

### 4. Switch the pages on
At the top of `submit-client.js` (repo root), set `SUBMIT_URL` to the Web app URL and `GOOGLE_CLIENT_ID` to the Client ID. Then commit and push.

## Day to day

- **New player:** nothing to do. They sign in, choose "New player…" and type their name. It's linked when they submit.
- **Someone picked the wrong name, or uses a new Google account:** in *Script properties*, delete (or edit) their `USER_<email>` line. Next time they sign in, they choose again.
- **Sign everyone out:** delete `SESSION_SECRET` in *Script properties*. The script makes a new one, and every session from before stops working.
- **Changing `Code.gs`:** paste the new version, then *Deploy* → *Manage deployments* → edit (pencil) → Version: *New version* → *Deploy*. This keeps the same URL. A *New deployment* would get a new URL instead.
- **A submission didn't show up:** check the repo's Actions tab for the "Record a submission" run. Its log says why it was rejected.
