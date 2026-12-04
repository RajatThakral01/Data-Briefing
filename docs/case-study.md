# Case study: Data Briefing

*An AI analyst for people who aren't analysts.*

![The briefing](images/briefing.png)

## The problem

Most small and mid-sized businesses keep their numbers in spreadsheets: an export from the shop, the CRM, the ad
platform or the HR system. The answers to "how are we doing, and what should we do about it?" are in there.
Getting them out takes an analyst, a BI tool, or an evening with pivot tables.

General-purpose AI chat tools look like a shortcut, but they have two problems for a business user:

1. **You can't tell when a number is wrong.** A confident sentence with a made-up percentage reads exactly like
   a correct one.
2. **You have to know what to ask.** A blank chat box gives no help with the questions that matter.

## What we built

Data Briefing takes a file and returns a briefing, not a chat box. Within about 20 seconds it:

- **reads every column** and explains it in plain words: what it means, how it's used, and whether it holds
  personal data;
- **cleans the data** and says what it did. Safe fixes happen automatically. Judgement calls are asked
  ("Bombay and Mumbai look like the same city. Merge them?");
- **finds what matters**: changes on last year, trends, gaps between groups, concentration risk, unusual months
  and at-risk groups, ranked by business impact;
- **explains what's driving an outcome** such as customer churn or staff attrition, honestly labelled as
  "linked to", never "causes";
- **writes the briefing**: a headline, the story and what to do next;
- **answers questions** in plain English, with a chart, the table and the exact query behind it.

## Key decisions

**Numbers come from code, words come from the AI.** This is the decision everything else rests on. Every figure
the user sees is computed by ordinary, tested code. The AI (Claude Haiku) is given placeholders instead of
digits and writes sentences around them. A verifier then rejects any text containing a number that didn't come
from the code. Result: 100% of the numbers in AI-written text trace back to a computed value.

**The AI never sees personal data.** Names, emails, phone numbers and ID numbers are detected automatically and
replaced with pseudonyms before anything reaches the model. When answering questions, personal columns can be
counted but never listed, and private figures such as salaries are only shown for groups of 10 or more.

**Questions become read-only queries, not guesses.** For a question, the AI writes one database query. The query
is checked against a strict allow-list and run in a sandbox with a time limit. The answer is then written from
the actual result, with the same number check.

**Ask before assuming.** An automatic tool that silently merges "New Delhi" into "Delhi" will sometimes be wrong
in a way the user never sees. Safe fixes are automatic, judgement calls are questions, and every change can be
undone.

**One page, written for the reader.** No tabs, no settings to learn, no jargon. The report reads top to bottom
like a briefing from a good analyst, and it prints cleanly to PDF for forwarding to a boss.

**It degrades gracefully.** If the AI is unavailable or the demo's daily budget is used up, every step falls
back to rules and templates. The numbers, charts and checks still work.

## Results

| | |
| --- | --- |
| Questions answered correctly (120 test questions, checked against independent calculations) | **98%** |
| Attempts to extract personal data or break out of the sandbox that were refused | **10 of 10** |
| Typical time to answer a question | **3.6 seconds** |
| Time from upload to full briefing | **12–22 seconds** |
| AI cost of one full report | **under half a US cent** |

![Ask AI](images/ask.png)

## Under the hood

Python and FastAPI on the backend, with pandas for computation, DuckDB as the query sandbox and scikit-learn
for driver analysis. Next.js and a small custom design system on the front. Claude Haiku 5.5 with structured
outputs for every AI step, and an audit log recording every call's cost, latency and outcome. It ships as two
Docker images behind Caddy, with per-visitor limits and a daily spend cap so the public demo can't run up a
bill.

## What's next

- Saved reports and sharing links
- Connecting directly to Google Sheets, Shopify and common CRMs instead of uploading files
- A private, client-installable version with sign-in for teams

---

*Try it with one of the sample datasets, or bring your own spreadsheet. Nothing is kept for more than 24
hours.*
