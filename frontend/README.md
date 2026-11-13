# Tally web app

React + TypeScript single-page app (Vite), deployed on Vercel. It talks only to the Tally API (`../backend`).
Design follows the approved hi-fi screens in `design/hifi-svg` (colours and type in `src/styles.css`).

## Run locally

```bash
# 1. API (in another terminal)
cd backend && uvicorn app.main:app --reload        # http://127.0.0.1:8000

# 2. Web app
cd frontend
npm install
cp .env.example .env.local                         # VITE_API_URL=http://127.0.0.1:8000
npm run dev                                        # http://localhost:5173
```

The API only accepts requests from `TALLY_FRONTEND_ORIGIN` (default `http://localhost:5173`).

## Tests

| Command | What it checks |
|---|---|
| `npx tsc -p .` | Type-check |
| `npm test` | Unit tests (money formatting and parsing) |
| `npm run e2e` | Browser tests of the main flows on a phone and a desktop viewport. Needs the API and `npm run dev` running. |

CI runs all of these on every push (`.github/workflows/ci.yml`).

## Screens

| Route | Screen | SRS |
|---|---|---|
| `/login`, `/register` | Sign in, create account (privacy notice) | 4.1 |
| `/` | Home: free to spend, review prompt, setup checklist, pots, quick actions | 4.2, 4.5 |
| `/review` | Give each transaction an intent and a pot; problems the importer couldn't read | 4.7, 4.8 |
| `/pots` | Pots, protected pots, move money | 4.5, 4.6 |
| `/accounts` | Accounts, CSV import, check balance | 4.2, 4.4, 4.11 |
| `/transactions` | Search, filter, re-sort, send back to review, export CSV | 4.8 |
| `/summaries` | Monthly spending by pot and by merchant | 4.12 |
| `/afford` | Can I afford it? (read-only preview) | 4.10 |
| `/settings`, `/settings/forwarding` | Email forwarding setup, smart suggestions opt-in, delete my data | 4.3, 4.9, 6.2 |

## Deploy (Vercel)

New Vercel project from the same repo, **Root Directory** `frontend`, framework Vite (auto-detected).
Set `VITE_API_URL` to the backend URL. `vercel.json` sends every route to `index.html`.
Then set the backend's `TALLY_FRONTEND_ORIGIN` to this project's URL.
