# Phone test app

One fixed address to install on a phone. It always runs the newest work: the last pull request that was
pushed to, or `main` after a merge. The installed app stays the same; what it opens changes by itself.

## How it works

1. `.github/workflows/phone-test.yml` runs on every push to a pull request and every merge to `main`. It takes
   the pull request as merged into `main`, applies `tools/phone-test/prepare.mjs`, and replaces the branch
   `phone-test` with the result. Never commit to that branch; it is overwritten.
2. Two extra Vercel projects, `tally-test-web` and `tally-test-api`, treat `phone-test` as their production
   branch, so their addresses never change.
3. An open or resumed app checks which build is live and reloads when it changes. An orange label names the
   pull request for five seconds. A build that fails leaves the previous one running.

It is a fixed address rather than a redirect because an iPhone ties an installed app, its sign-in and its saved
data to one address, and because normal previews ask for a Vercel login.

**Separate from real data.** The test API has its own database and never gets the live one. Its build
(`backend/scripts/phone_test.py`) refuses a database that already has users it didn't create. The bank alert
inbox isn't connected.

**Developers only.** The page itself is public, but only emails in `TALLY_ALLOWED_EMAILS` can create an account.
Emails aren't verified, so sign up every listed address right away.

**Test data.** Branches can have different database changes. Each version's data is set aside and brought back
when that branch returns. A version seen for the first time starts empty, or from the version it builds on.
Your sign-in carries over.

A pull request that conflicts with `main` isn't published until the conflict is fixed. To choose one yourself:
GitHub, Actions, **Phone test app**, **Run workflow**, and type its number.

## One-time setup

1. **Test API.** In Vercel, Add New, Project, import this repository again. Name `tally-test-api`, root
   directory `backend`. Add `TALLY_PHONE_TEST` = `1` and `TALLY_ALLOWED_EMAILS` = the developers' emails,
   separated by commas. Deploy.
2. **Test database.** In that project: Storage, create a **new** Neon database and connect it. Don't pick the
   existing one.
3. **Test app.** Import the repository once more. Name `tally-test-web`, root directory `frontend`, no variables.
   Don't use it yet: until step 6 it is an ordinary build that talks to the live API.
4. **Tell GitHub.** Repository Settings, Secrets and variables, Actions, Variables: add `PHONE_TEST_API_URL` =
   the address of `tally-test-api`, such as `https://tally-test-api.vercel.app`. Then run the workflow
   once, which creates the `phone-test` branch.
5. **Follow the branch.** In both test projects: Settings, Environments, Production, set the branch to
   `phone-test`. Settings, Build and Deployment, Ignored Build Step: **Only build production**.
6. **Run the workflow again.** When both projects have deployed, open the `tally-test-web` address. The orange
   label must appear. Sign up, then Share, Add to Home Screen. It installs as **Tally Test**, with an orange icon.

To try Ask Tally, also add `TALLY_GROQ_API_KEY` to `tally-test-api`. Google sign-in, password reset emails
and push notifications are off there.
