# How to commit your part

Commit under your own GitHub account so the history shows who did the work.

## One-time setup

1. Accept the collaborator invite for `hamxa296/Tally` (check your email or GitHub notifications).
2. Install Git, then set your own name and the email on your GitHub account:
   ```
   git config --global user.name "Your Name"
   git config --global user.email "you@example.com"
   ```
3. Clone the repo:
   ```
   git clone https://github.com/hamxa296/Tally.git
   cd Tally
   ```

## Each time you add something

1. Pull first: `git pull`
2. Make a branch: `git switch -c your-name/what-you-did`
3. Edit or add your files (documents go in `docs/`).
4. Commit in small steps, at most 5 files each, with a clear message:
   ```
   git add docs/<your files>
   git commit -m "SRS: add reviewer notes for section 4"
   ```
5. Push the branch: `git push -u origin your-name/what-you-did`
6. Open a pull request on GitHub and ask a teammate to review it. Merge after approval.

## Rules

- Only commit work you actually did. Never use someone else's name or email.
- If you worked on something together, add the other person as co-author in the commit message:
  `Co-authored-by: Name <their-github-email>`. Only do this with their agreement.
- Never commit passwords, keys or `.env` files.
- Issues and pull-request reviews also count as contributions; use them.

## Who commits what (next phase)

| Area | Folder | Owner |
|---|---|---|
| AI assistant | `backend/app/services/assistant*`, `docs/06-implementation/TBD-2-LLM-Options.md` | Saad |
| Frontend polish | `frontend/` | Ibrahim |
| Test reports | `docs/` and `backend/tests`, `frontend/e2e` | Nohail |
| Documentation | `docs/` | Saad |
