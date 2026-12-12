# Audit todo list

Merged from two reviews done on 12 December 2026:

- **PDF**: `Sparring_Partner_Weakness_Audit.pdf`, 16 issues (numbered #1 to #16).
- **Review**: the weak-area review document, 35 issues (ids H1, D2, U6 and so on).

Status: ✅ done · 🟡 partly done (what's left is given) · ⏸ deferred (reason given).

## 1. Trust and hallucination

| # | Task | Source | Status |
|---|---|---|---|
| 1 | Reject a finding whose numbers (amounts, %, years, phone numbers, street numbers) are not in the quote or source text | PDF #1, H1 | ✅ |
| 2 | Show the verified quote as the main text in the evidence panel, and the finding as a summary | PDF #1, H1 | ✅ |
| 3 | Add an `undated` confidence label; the advisor says "an undated source says" | PDF #2, H5 | ✅ |
| 4 | Search `prior_failures` and `funding` with `topic="news"` so results carry dates | PDF #2, H5 | ✅ |
| 5 | `confirmed` needs 2+ domains of type news or independent data, and never unattributed or self-interested numbers | H2, H3 | ✅ |
| 6 | Strip every model-written markdown link and bare URL before rendering; only evidence links survive | PDF #3 | ✅ |
| 7 | Escape model text before any HTML rendering | PDF #4 | ✅ |
| 8 | A contact is kept only if its name appears in the cited evidence; a phone number only if it appears in the source | PDF #6, U8 | ✅ |
| 9 | A "met" check that cites only conversation turns must quote the founder's answer word for word | PDF #6, U4 | ✅ |
| 10 | Check whether a named business is in the right city (same-name confusion) | H4 | ⏸ needs entity resolution; out of scope today |

## 2. Retrieval and duplicates

| # | Task | Source | Status |
|---|---|---|---|
| 11 | De-duplicate search results by normalized URL (same ref, merged text) | PDF #7, D1 | ✅ |
| 12 | Reject a finding with the same URL and quote as an existing one | D1 | ✅ |
| 13 | Refuse near-duplicate search queries without spending budget | PDF #7 | ✅ |
| 14 | Track new URLs per search in the trace | PDF #7 | ✅ |
| 15 | Claim check: only local, factual, decision-relevant claims from the latest answer, with a neutral search query; skip claims already checked; reject leading queries | PDF #8, D2, D4 | ✅ |
| 16 | Claim-check findings get the right category | PDF #8, D5 | ✅ |
| 17 | Run the claim check before asking the question, so the question is generated once; the final answer is checked too | PDF #13, D3 | ✅ |
| 18 | Read the top official (.gov / .org) regulation and funding pages in full after the scan | PDF #9, D7 | ✅ |
| 19 | Regulation research covers zoning and certificate of occupancy | U6 | ✅ |

## 3. Report and user value

| # | Task | Source | Status |
|---|---|---|---|
| 20 | "Not asked yet" status for areas the advisor never raised | U1, PDF #16 | ✅ |
| 21 | Next-step labels: Ready, Almost there, Start here, Not asked yet | U2, PDF #16 | ✅ |
| 22 | The legal-compliance check blocks "Ready" | U3 | ✅ |
| 23 | Match report checks by id, not exact text; log any check that was not assessed | U5 | ✅ |
| 24 | "What you already have going for you" section | PDF #16 | ✅ |
| 25 | Download the report as Markdown | PDF #15, U7 | ✅ |
| 26 | Tell the founder when the location was assumed | PDF #15 | ✅ |
| 27 | Save sessions across a page refresh; follow-up chat; re-run progress tracking | PDF #15, #16, U9 | ⏸ larger features |

## 4. Robustness and efficiency

| # | Task | Source | Status |
|---|---|---|---|
| 28 | Friendly error message instead of a traceback; the session is kept | PDF #12, R1 | ✅ |
| 29 | Strip whitespace from API keys; never show a key in an error or trace | PDF #12 | ✅ |
| 30 | Hide Streamlit error details (`.streamlit/config.toml`) | PDF #12 | ✅ |
| 31 | Prompt caching for the research loop | PDF #13, D6 | ✅ |
| 32 | Trace keeps `topic_key`; redacts real secret names and secret values only | T7 | ✅ |
| 33 | Shorter Claude timeout and fewer retries | R2 | ✅ |
| 34 | Extract tool limits agree (3 refs); grouped citations like [E1, E2] become links | R3 | ✅ |

## 5. Testing and evaluation

| # | Task | Source | Status |
|---|---|---|---|
| 35 | Risk recall matches whole words and scores the advisor's questions only; generic keywords removed | PDF #5, T1 | ✅ |
| 36 | "False claim caught" needs the keyword in a question that also cites evidence | T2 | ✅ |
| 37 | Injection test compares the injected pitch with the same pitch without the injection | T3 | ✅ |
| 38 | Harder personas: confident-but-wrong and terse-but-correct; prompts no longer copy the checklist | PDF #10, T4 | ✅ |
| 39 | Research once per repeat and fork the session for each persona | PDF #14 | ✅ |
| 40 | Eval metric: share of evidence with a known date | PDF #2 | ✅ |
| 41 | GitHub Actions workflow runs pytest on every push and pull request | PDF #11 | ✅ |
| 42 | Test that progress callbacks run only on the main thread | PDF #11 | ✅ |
| 43 | Headless UI test of the Streamlit app with fake clients | PDF #11 | ✅ |
| 44 | Regression test for each fix above | T6 | ✅ |
| 44b | Figure check counts the page title and URL (a live run rejected an address that was only in the title) | live run | ✅ |
| 44c | Answers that contradict the evidence earn no credit (eval: confident-but-wrong beat terse-but-correct 9 vs 1) | eval | 🟡 code-checked contradictions added; rerun narrowed it to 7 vs 5, not closed |
| 45 | Label 40 to 60 questions by hand and report grader agreement | PDF #11, T5 | ⏸ needs a human labeller |
| 46 | Commit eval results with numbers | T5 | 🟡 three runs committed in `docs/eval-results/` and summarized in the README; the full run (8 pitches × 3 repeats) is still to do |

## 6. Story

| # | Task | Source | Status |
|---|---|---|---|
| 47 | Remove leftover "investor" wording from code and the missing-key message; README rewritten | M1 | ✅ |
| 48 | Sourced Detroit facts and a founder quote in the README | M2 | ⏸ needs real sources from the team |
| 49 | Demo video | M3 | ✅ 2:15 narrated recording of a live run (intro, demo, close); [on Google Drive](https://drive.google.com/file/d/1B5nfJkOdVP-0l-HPuGIJIGmG759xtMVc/view), linked from the README |
