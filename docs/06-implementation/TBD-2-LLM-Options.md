# TBD-2: Which LLM for suggestions?

13 November 2026. Decision needed from the team. Nothing here is built yet.

## Where the LLM fits

Tally already suggests a pot without any AI service. Both of these run on our own server for free:
1. **Payee baseline:** same payee as before, so the same pot as before.
2. **Naive Bayes classifier:** learns from words in payee names, the amount range, the account and the source, so "Daewoo Express Lahore" is placed like "Daewoo Express".

The LLM would only be asked when both of those have no answer, mostly first-time payees, and only for users who switched on *AI suggestions* (REQ-SUG-06). Its answer goes through the same schema and evidence checks as the other two (REQ-SUG-03).

## Expected volume for 500 users

- About 4 alerts per user per day gives roughly 60,000 transactions a month.
- If about 20% reach the LLM, that is **about 12,000 calls a month (about 400 a day)**.
- Each call is about 900 input tokens (the transaction plus about 30 of the user's earlier sorted ones) and about 80 output tokens.

## Options

| Option | Price | Fits 400 calls/day? | Notes |
|---|---|---|---|
| **Claude Haiku 5.5** (Anthropic API) | $0.10 per million input tokens, $0.50 per million output | Yes | About $0.00013 per call, **about $1.60/month**, roughly PKR 450, inside the PKR 3,000 cap with room for evaluation. Paid, but predictable. |
| **Groq free tier**, `llama-3.1-8b-instant` | Free | Yes | 30 requests/min, 14,400/day, 500K tokens/day. 500K tokens is about 550 calls/day, tight at peaks. Smaller model, so less accurate. |
| **Groq free tier**, `gpt-oss-120b` | Free | Barely | 1,000 requests/day but only 200K tokens/day, about 220 calls/day. Not enough. Limits are per organisation. |
| **Gemini free tier** (Flash / Flash-Lite) | Free | Uncertain | Google cut free-tier limits by 50–80% in Dec 2025 and changed them again in April 2026. Too unstable to depend on. |

## Recommendation

1. **Evaluate first, as SC-01 requires.** Label 150+ of your own transactions, then run `python -m scripts.evaluate_suggestions you@example.com`. It compares the baseline and naive Bayes now. The LLM is added as a third provider for the comparison.
2. If the LLM clearly beats `baseline+nb` on new payees, use **Claude Haiku 5.5** with a hard monthly spend cap (REQ-SUG-08). About $1.60/month is predictable and well inside the budget.
3. Groq `llama-3.1-8b-instant` is the fallback if the team wants PKR 0. Expect lower accuracy and occasional rate-limit misses; a miss just means no suggestion.

## Before integrating any provider

- Check its data-retention and training terms for API data (part of TBD-2's original wording).
- Prompts contain only the payee name, amount, date, and the user's earlier sorted payees and pots. Never account numbers or email content (REQ-SUG-02, REQ-SUG-06).
