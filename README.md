# Tally

A budgeting app for students who keep money in several bank accounts and wallets.
Tally separates **accounts** (where money sits) from **pots** (what money is for),
captures transactions automatically from forwarded Meezan Bank and NayaPay alert emails,
and suggests what each transaction was for using an LLM or ML classifier.

GIKI Software Engineering project, BS AI 5th semester, Group 3.

## Repository layout

```
docs/
  01-feasibility/      Feasibility Report (v1.2, submitted)
  02-scope/            Scope Document (v1.0, submitted) + Scope Change Log
  03-srs/              Software Requirements Specification
  04-elicitation/      Interview guide, questionnaire, Google Form script
    interviews/raw/    Interview notes (private, git-ignored)
    questionnaire/raw/ Survey responses (private, git-ignored)
  templates/           Official IEEE SRS template
backend/               FastAPI application services
frontend/              React web client (deployed on Vercel)
email-worker/          Cloudflare Email Worker for alert ingestion
ml/                    Suggestion model evaluation (LLM vs ML classifier)
data/
  synthetic/           Synthetic test data (safe to commit)
  real/                Real redacted alerts (private, git-ignored)
```

## Documents

| Document | Status |
|---|---|
| [Feasibility Report v1.2](docs/01-feasibility/Feasibility-Report-v1.2.pdf) | Submitted |
| [Scope Document v1.0](docs/02-scope/Scope-Document-v1.0.pdf) | Submitted |
| [Scope Change Log](docs/02-scope/Scope-Change-Log.docx) | SC-02, SC-03 proposed |
| [SRS v1.0](docs/03-srs/SRS-v1.0.docx) | Draft, awaiting elicitation sources |
| [Interview Guide](docs/04-elicitation/interviews/Interview-Guide.docx) | Ready |
| [Questionnaire](docs/04-elicitation/questionnaire/Questionnaire.docx) | Ready ([form script](docs/04-elicitation/questionnaire/create-google-form.gs)) |
| [Alert email analysis (DOC-01 to DOC-03)](docs/04-elicitation/document-analysis/Alert-Email-Analysis.md) | Done |
| [Email privacy and OTP protection](docs/security/email-privacy.md) | Layers 0 and 2-6 built; worker layer pending |
| [Backend](backend/README.md) | Ledger, auth, Meezan/NayaPay/Askari parsers, counterparties, 304 tests |

## Stack

React (Vercel) · Python/FastAPI · PostgreSQL (SQLite for dev/tests) · Cloudflare Email Workers

## Team

| Member | Role |
|---|---|
| Hamza Arif | Backend and ledger lead |
| Saad Hasan Ellahie | AI and import lead |
| Ibrahim Umar | Frontend lead |
| Nohail Faraz | QA and product lead |

## Data rule

Never commit real transaction data, account numbers, raw survey responses or interview notes.
Put them in the git-ignored `raw/` and `data/real/` folders.
