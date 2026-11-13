# Tally: Deployment and Free-Tier Capacity

Version 1.0, 13 November 2026. Implements SCL SC-05; closes SRS TBD-1 and TBD-6.

Goal: run Tally for **at least 500 users at PKR 0 a month**.

## 1. Architecture

```
User's Gmail ──(filter: forward bank alerts)──▶ tally.inbox+<token>@gmail.com   (one shared Gmail inbox)
                                                        ▲ IMAP/TLS, then permanent delete
cron-job.org ──every 5 min, X-Cron-Secret──▶ Vercel: FastAPI  /internal/poll-inbox
Browser ──HTTPS──▶ Vercel: React client  ──▶ Vercel: FastAPI  ──▶ PostgreSQL (Supabase or Neon)
```

| Part | Service (free tier) | Notes |
|---|---|---|
| Frontend | Vercel Hobby | React (Vite) static build, served from the CDN; its own Vercel project |
| API | Vercel Hobby (Python function) | Zero-config: Vercel finds `app` in `backend/app/main.py` |
| Database | Supabase Free **or** Neon Free | Same code; only `TALLY_DATABASE_URL` changes (Section 4) |
| Alert inbox | Gmail (new, dedicated account) | Plus-addressing gives every user a private address |
| Scheduler | cron-job.org | Vercel Hobby cron runs at most once a day, so an external one is needed |

Vercel Hobby is for non-commercial use only. That fits a course project; charging users would require Pro.

## 2. Free-tier limits that matter

Checked 13 November 2026 on the providers' pricing pages.

| Provider | Limit | What happens when it runs out |
|---|---|---|
| Vercel Hobby | 4 hours of active CPU a month, 1M function invocations, 300 s max duration | Feature paused until 30 days have passed |
| Neon Free | 100 compute-unit hours a month (0.25 CU minimum, so 400 awake hours); 1 GB storage; scales to zero after 5 idle minutes; 6-hour restore window | Compute suspended until next month; storage over 1 GB blocks writes |
| Supabase Free | 500 MB database; shared CPU, 500 MB RAM; 5 GB egress; no compute-hour cap; paused after 1 week with no activity; no backups | 2 active projects per account |
| Gmail | 15 GB storage; IMAP download about 2.5 GB a day | Mail is deleted after processing, so storage stays near zero |

## 3. Measured costs

Measured on PostgreSQL 16 with the real backend, 13 November 2026.

| Measurement | Result |
|---|---|
| Cold start (importing the app) | about 0.5 s CPU |
| Typical API request (summary, transaction list, pots, posting) | 3 to 7 ms CPU |
| Register or login (bcrypt) | about 0.3 s CPU |
| Poll with an empty inbox | a few ms CPU plus one IMAP/TLS round trip; **no database connection** |
| Storage per imported transaction (transaction, two journal entries, postings, indexes) | about 1.4 KB |

## 4. Capacity for 500 users

**Model** (per daily-active user): 3 app sessions a day, about 10 requests each, 4 bank alerts a day, active 08:00 to 24:00, login about once a week.

### Vercel (fits)

| Use | Per month | CPU |
|---|---|---|
| API requests | 500 × 30 × 30 = 450,000 | about 0.75 to 1.5 h (6 to 12 ms each, allowing for slower Vercel CPUs) |
| Logins | about 2,000 | about 0.2 to 0.3 h |
| Polls every 5 minutes | 8,640 | about 0.6 h, assuming the overnight polls are cold starts |
| **Total** | about 460,000 invocations (46% of 1M) | **about 1.6 to 2.4 h of the 4 h** |

Do not poll every minute. A cold start on each of 43,200 polls could use all 4 CPU-hours on its own.

### Database: Neon Free does not fit 500 active users

Neon bills compute for every minute the database is awake, and it stays awake for 5 minutes after each query. A simulation of the model above (`tools/capacity/neon_awake.py`) gives:

| Daily-active users | Awake hours a month (cap 400) |
|---|---|
| 10 | about 200 |
| 25 | about 350 |
| 50 | about 445 (over) |
| 100 to 500 | about 480 (awake all day) |

Above roughly 40 to 50 daily-active users, the database never sleeps during the day. It runs out around day 25, and the API is down until the next month. Polling less often does not help, because user traffic alone keeps it awake.

### Database: Supabase Free fits on compute, and storage sets a time limit

Supabase Free has no compute-hour cap. Its limit is the 500 MB database.

| Alerts per user per day | Growth with 500 users | Time to 500 MB |
|---|---|---|
| 4 (model above) | about 84 MB a month | about 5 to 6 months |
| 2 | about 42 MB a month | about 11 months |

That covers the semester and the pilot. Before the database fills: start a second free project (Supabase allows 2) for new users, archive old journal detail, or move to a paid plan. Supabase pauses a project after a week with no activity, but the 5-minute poller keeps it active. Supabase Free has no backups, so take a weekly encrypted `pg_dump` (Section 7).

### Recommendation

| Stage | Database |
|---|---|
| Development, previews, pilot with up to about 40 daily-active users | Neon Free. It has branching and a 6-hour restore window. |
| 500 users | **Supabase Free** |

The switch is one environment variable (`TALLY_DATABASE_URL`) plus `alembic upgrade head`. No code changes.

## 5. Setup, step by step

### 5.1 Ingestion inbox (Gmail)
1. Create a new Gmail account only for Tally, for example `tally.inbox@gmail.com`. Never use a personal account.
2. Turn on 2-Step Verification. Then go to Google Account > Security > App passwords and create one for "Tally IMAP".
3. In Gmail, go to Settings > Forwarding and POP/IMAP and make sure IMAP is enabled.

### 5.2 Database
- **Neon:** create a project, then copy both connection strings: the **pooled** one (host contains `-pooler`) for Vercel, and the **direct** one for migrations.
- **Supabase:** create a project. Under Connect, copy the **transaction pooler** string (port 6543) for Vercel and the **direct or session** string for migrations.

On your laptop, run the migrations against the direct string:

```bash
cd backend
TALLY_DATABASE_URL="<direct connection string>" alembic upgrade head
```

### 5.3 Backend on Vercel
1. Create a Vercel project from the GitHub repo and set **Root Directory** to `backend`.
2. Add these environment variables (Production):

| Variable | Value |
|---|---|
| `TALLY_DATABASE_URL` | Pooled connection string |
| `TALLY_SECRET_KEY` | `python -c "import secrets; print(secrets.token_urlsafe(48))"` |
| `TALLY_FRONTEND_ORIGIN` | The frontend URL, for example `https://tally-web.vercel.app` |
| `TALLY_INBOX_ADDRESS` | `tally.inbox@gmail.com` |
| `TALLY_IMAP_PASSWORD` | The app password from 5.1 |
| `TALLY_CRON_SECRET` | Another long random string |

3. Deploy. Then open `https://<backend>.vercel.app/docs` to check it is running.

### 5.3b Frontend on Vercel
1. Create a **second** Vercel project from the same repo and set **Root Directory** to `frontend`. Vercel detects Vite.
2. Add `VITE_API_URL` = the backend URL from 5.3, for example `https://tally-api.vercel.app`.
3. Deploy, then set the backend's `TALLY_FRONTEND_ORIGIN` to this frontend URL and redeploy the backend. The API refuses requests from any other site (CORS).

### 5.4 Scheduler (cron-job.org)
Create a free account and add a job:
- **URL:** `https://<backend>.vercel.app/internal/poll-inbox`, method **POST**
- **Schedule:** every 5 minutes
- **Header:** `X-Cron-Secret: <TALLY_CRON_SECRET>`
- Turn on failure notifications.

A correct call returns `{"fetched": 0, "outcomes": {}}`. A wrong or missing secret returns 404.

### 5.5 First real test (closes TBD-3)
1. Register in Tally, then open Settings > Email forwarding and copy the address.
2. In your own Gmail, add that address under Settings > Forwarding. Within 5 minutes Tally shows Gmail's confirmation code; enter it in Gmail.
3. Create the filter Tally shows for your bank, with "Forward it to" set to that address.
4. Make a small real transaction and check it appears within 6 minutes.

If it is rejected, the bank's DKIM signature did not survive forwarding. Record it under TBD-3. Do not turn `TALLY_REQUIRE_DKIM` off in production without a team decision.

## 6. Security notes
- The poll endpoint returns 404 to anyone without the secret, so it is not discoverable.
- The inbox app password can read only Tally's own inbox, never a user's mailbox.
- A leaked forwarding address is not enough to inject transactions. The attacker would also need the bank's DKIM signature, and once a user confirms forwarding, mail must come from their own Gmail. Users can regenerate the address at any time.
- Every processed or rejected email is deleted permanently (moved to Trash, then expunged). If the database is down, mail stays in the inbox and is retried on the next run.

## 7. Operations
- **Usage:** check the Vercel Usage page (Active CPU) and the database dashboard weekly for the first month, and compare against Section 4.
- **Backups (Supabase):** run a weekly `pg_dump`, encrypted before it leaves the machine. Never commit dumps to the repository: they contain real financial data.
- **Secrets:** rotate `TALLY_CRON_SECRET` and the app password if a team member leaves.
