# 🥊 Main Street Sparring Partner

[![tests](https://github.com/Sathwikkolli/main-street-sparring-partner/actions/workflows/tests.yml/badge.svg)](https://github.com/Sathwikkolli/main-street-sparring-partner/actions/workflows/tests.yml)

**Track: Main Street · Detroit** · Claude Community × Tavily Build Day, December 12, 2026

**🚀 [Try the live app](https://sathwikkolli-main-street-sparring-partner-app-ekbpqt.streamlit.app/)** · **▶️ [Watch the 2-minute demo](https://drive.google.com/file/d/1B5nfJkOdVP-0l-HPuGIJIGmG759xtMVc/view)**: a real live meeting, recorded end to end.

**Before a Detroit founder signs a lease, a tough local advisor researches their block live, asks the three questions they're least ready for, and hands them a plan: what to fix, what to find out, and who to call.**

## At a glance

| | |
|---|---|
| **Local impact** | Built for first-time owners on Detroit corridors like Livernois. Research targets their block: nearby competitors, local closures, City of Detroit permits and zoning, Detroit grant programs. |
| **It works** | [Deployed on Streamlit Community Cloud](https://sathwikkolli-main-street-sparring-partner-app-ekbpqt.streamlit.app/). A live run takes about 76 s end to end. 66 tests (including headless UI tests) run on every push. → [Demo video](https://drive.google.com/file/d/1B5nfJkOdVP-0l-HPuGIJIGmG759xtMVc/view) · [What a meeting looks like](#what-a-meeting-looks-like) |
| **Real Claude + Tavily** | A Claude research agent decides what to search and when to stop. Tavily `search` and `extract` run live. Every call is visible in the app's "Behind the scenes" tab. → [How it works](#how-it-works) |
| **Originality** | It's a sparring partner, not a chatbot. It challenges the founder's claims with cited local evidence, and code enforces every trust rule. → [Trust, enforced by code](#trust-enforced-by-code) |
| **Usefulness** | The founder leaves with homework, the offices to call (only ones named in the sources), and a downloadable report. → [The report](#the-report) |

## The problem

First-time business owners in Detroit often learn the expensive facts **after** they sign a lease. The Health Department must approve a plan review before any build-out starts. A competitor down the street already sells the same dish. The last business in that space closed. The grant round they qualified for has already closed.

A consultant costs money. A generic chatbot can't see what's on Livernois Avenue today, and it will confidently make things up. This tool gives founders a free practice meeting first, with every claim traceable to a real local source.

## What a meeting looks like

From a live run on December 12, 2026. The pitch: *"A Caribbean takeout on Livernois Avenue (Avenue of Fashion). $14 jerk chicken plates. I have $40,000 saved. There's no Caribbean food on Livernois."*

1. **Live research (48 s).** Five parallel Tavily searches (competitors, closures, permits and zoning, funding, local market), then three official city and grant pages read in full. Ten findings were recorded, each with a verbatim quote and a source link.
2. **Round 1 catches the false claim.** *"Jerk at Nite is at 19163 Livernois on the Avenue of Fashion, selling jerk chicken and oxtail, and takes pickup and delivery … [E1][E2]. That's an undated company website, so I can't tell you for sure they're open today …"*
3. **Round 3 turns a weak answer into a concrete protection.** The founder said: *"I haven't looked into permits yet, I figured the landlord handles that."* The advisor replied: *"… the Health Department has to approve a plan review before any construction or remodeling starts [E5] … Would you be willing to make your lease depend on passing that plan review …?"*
4. **The report:** readiness by area, the three things to do before signing, homework for each unknown number, and **who to call**. In this run that was the Detroit Health Department and Motor City Match, each linked to the page it came from.

In the [recorded demo run](https://drive.google.com/file/d/1B5nfJkOdVP-0l-HPuGIJIGmG759xtMVc/view), a different session of the same pitch, the founder claimed that no one nearby caters for the churches on the corridor. The claim check searched that claim live and found other Caribbean spots on Livernois, though none of the results said whether they cater. The next question reported that and built a rough estimate with the founder.

## How it works

```mermaid
flowchart LR
    P[Pitch] --> I[Intake<br/>Claude: structured profile<br/>+ one query per angle]
    I --> S[Scan<br/>Tavily: 5 parallel searches<br/>+ read official pages]
    S --> R[Research agent<br/>Claude tool loop:<br/>record · search · extract · finish]
    R --> L[(Evidence ledger<br/>code-enforced rules)]
    L --> Q[3 advisor rounds<br/>Claude asks one cited question]
    Q -->|founder answers| C[Claim check<br/>Claude picks a local claim<br/>Tavily searches it]
    C --> L
    Q --> RR[Readiness report<br/>Claude judges · code scores]
    L --> RR
```

| Phase | Claude | Tavily |
|---|---|---|
| **Intake** | Sonnet 5.5 extracts the business, location and the founder's claims, and writes one search per angle | — |
| **Research** | **An agent loop** (Sonnet 5.5): records findings, chooses the riskiest angle to dig into, decides when to stop | `search` on 5 angles in parallel (news search for closures and funding, so results carry dates); `extract` on official `.gov` / `.org` pages; follow-up `search` / `extract` on demand |
| **Advisor** | One question per round, citing evidence, worded to match how confident the evidence is. First-timers get a rough estimate to react to, not a demand for numbers they don't have | — |
| **Claim check** | Haiku 5.5 picks at most one *local, factual* claim from each answer and writes a neutral query | One live `search`; findings go through the same ledger rules |
| **Report** | Sonnet 5.5 judges 16 observable checks, flags answers that contradict the evidence, and lists strengths, homework and contacts | — |

Only research is agentic. Every other phase is a single structured call, so each part can be tested on its own. That choice and the alternatives are recorded in [`docs/design.md`](docs/design.md).

## Trust, enforced by code

Every rule below is plain Python in the code path, not a request in a prompt, and each has a test.

| Guarantee | How | Where |
|---|---|---|
| **No invented links** | Claude cites ids like `[E3]`; code turns them into links. Any link or URL Claude writes itself is stripped, and model text is HTML-escaped. | `session.link_cites`, `session.render` |
| **No invented quotes** | A finding's quote must appear verbatim in the page Tavily returned, or it's rejected and the agent is told why. | `ledger.record` |
| **No invented figures** | Every amount, percentage, year, phone number or street number in a finding must appear in its source. | `ledger.unsupported_numbers` |
| **Honest confidence** | Code labels each finding *confirmed* (2+ independent news or data sites, never unattributed numbers), *single source*, *undated*, *stale* (more than 18 months old) or *contested*. The advisor's wording follows the label. | `ledger.confidence` |
| **No duplicates** | One reference per page, repeated quotes rejected, near-duplicate searches refused without spending budget. | `ledger.add_results`, `tools.search` |
| **No invented contacts** | A contact is kept only if the cited source names it, and a phone number only if the source lists it. | `readiness.resolve_contacts` |
| **No unsupported judgments** | A "met" check needs a valid citation. If it rests only on the conversation, it must quote the founder's answer word for word. | `readiness.apply_citation_rule` |
| **No credit for wrong answers** | A statement the evidence contradicts (a verified snippet plus a real citation) earns no credit, and the area's "consistent with the evidence" check fails. | `readiness.apply_contradictions` |
| **Bounded cost** | Research stops at 10 Tavily calls, 75 s or 12 agent turns; claim checks have their own cap of 3. Prompt caching reuses the research context. | `budget.py`, `research.run` |
| **Safe failure** | Founders see a plain message, never a traceback or an API key; keys are redacted from errors and traces. | `app.py`, `session.safe_error`, `trace.py` |

Pitches, answers and web pages are also marked as data, not instructions, in every prompt. That part is a prompt rule, not code, so the evals test it with an injection pitch.

## The report

- **Four areas, four observable checks each:** Competition · Permits & compliance (including zoning) · Local customers & market · Money.
- **Statuses read as next steps:** 🟢 Ready · 🟡 Almost there · 🔴 Start here · ⚪ Not asked yet. An area the advisor never raised isn't marked as failed, and a plan that may break a local rule can't show Ready.
- **What you already have going for you**, so a first attempt reads as a path, not a verdict.
- **Homework:** each number the founder doesn't know yet, why it matters, and a low-cost way to find it.
- **Who to call next:** only offices and programs named in the research, linked to the source.
- **Download** the whole meeting, report and sources as Markdown.

It measures how prepared the founder is. It never predicts whether the business will succeed.

## Testing and evaluation

**66 automated tests, no API keys needed**, run on every push by GitHub Actions (Python 3.12 and 3.13):

- Evidence rules: quote and figure checks, de-duplication, confidence labels, link stripping and HTML escaping.
- Phases: the claim check, citation rules, contact checks, contradiction checks, report statuses, and the research loop with scripted fake clients.
- **Headless UI tests** of the Streamlit app with `streamlit.testing`: a full three-round meeting, a simulated API outage (a friendly message, no key on screen, the pitch kept), and a missing key.

**Live run** (December 12, 2026, real Claude and Tavily): 76 s end to end, 10 findings, 3 official pages read in full, and 13,094 input tokens served from the prompt cache on the second research turn. The figure check fired once, on a street address that appeared only in the page title, so titles and URLs now count as source text (with a regression test).

**Eval harness** (`python -m evals.run`) on 8 Detroit test pitches, with risks written by a human before any run. They include a reworded pair, a false claim (barber licensing), a prompt injection and a nonsense pitch.

- Each repeat researches once, then forks the session for five simulated founders: prepared, unprepared, honest first-timer, **confident but wrong**, and **terse but correct**. Every founder faces the same evidence, so score differences come from the founder, not from research luck.
- The harness reports rates, not pass/fail:
  - risk recall on the advisor's questions (whole-word matching)
  - the share of evidence with a known date
  - the quote-verified rate and invalid citations
  - prepared beats unprepared
  - confident-but-wrong scores below terse-but-correct
  - false claims challenged with evidence
  - resistance to prompt injection, compared with the same pitch without the injection

**First eval results** (December 12, 2026: one repeat each, five simulated founders per pitch). Raw numbers are in [`docs/eval-results/`](docs/eval-results/).

| Metric | Livernois takeout | Barber (false claim) |
|---|---|---|
| Conversations whose questions raised **every** human-written risk | 4 of 5 | 4 of 5 |
| Mean share of risks raised | 93% | 90% |
| Quotes verified against the source | 100% | 100% |
| Invalid citations | 0 | 0 |
| Prepared founder beat unprepared | ✅ (9 vs 0) | ✅ (5 vs 0) |
| First-timer got homework and landed between the two | ✅ | ✅ |
| False claim challenged with evidence | — | 4 of 5 conversations |
| Confident-but-wrong scored below terse-but-correct | ❌ (9 vs 1) | ✅ (3 vs 5) |
| Evidence with a known publication date | 13% | 8% |

What this says:

- **The advisor finds the local risks, and nothing it cites is invented.** Every quote checks out against its source, and there are no invalid citations.
- **The report could reward confidence.** On Livernois, a founder who gave assured but wrong answers outscored one who gave short, correct answers (9 vs 1). We added the contradiction rule above and reran the same pitch. The gap narrowed to 7 vs 5, and every risk was raised in 5 of 5 conversations, but the wrong founder still came out ahead. Closing it is the next fix.
- **Most local web pages carry no publication date.** That's why the advisor often says "an undated source says…" rather than presenting them as current.

## Known limitations

We'd rather say these than have a judge find them:

- **Confidence can still beat correctness** in the report (7 vs 5 after the contradiction check). The model doesn't flag every wrong statement yet.
- **Small eval sample.** The results above are three runs on two pitches. They show direction, not stable rates.
- **The figure check covers numbers only.** A finding could still overstate a source in words.
- **Same-name businesses.** The agent is told to skip businesses in other cities, but code doesn't check it.
- **Grader calibration** (`--calibrate`) needs a human-labelled set that doesn't exist yet.
- **Sessions live in memory:** use the download button to keep a report.

The full audit, with every item and its status, is in [`docs/audit-todo.md`](docs/audit-todo.md).

## Run it

Requires Python 3.12+ and API keys for Anthropic and Tavily.

**Deployed version:** [the live app](https://sathwikkolli-main-street-sparring-partner-app-ekbpqt.streamlit.app/) runs on Streamlit Community Cloud from `main`, and redeploys on every push. Its keys live in the app's secrets. An optional `ACCESS_CODE` secret gates the app, and `MAX_MEETINGS` (default 5) caps meetings per visit.

Windows (PowerShell):

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env      # then add ANTHROPIC_API_KEY and TAVILY_API_KEY
streamlit run app.py
```

macOS / Linux:

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # then add ANTHROPIC_API_KEY and TAVILY_API_KEY
streamlit run app.py
```

Tests and evals:

```bash
pytest -q                                               # 66 tests, no keys needed
python -m evals.smoke                                   # one live session, printed step by step
python -m evals.run --pitch livernois_takeout --repeats 1
```

## Code map

| File | Role |
|---|---|
| `app.py` | Streamlit UI, with a "Behind the scenes" tab showing every call |
| `agent/session.py` | Wires the phases together; safe rendering; Markdown export |
| `agent/intake.py` | Pitch → structured profile and search queries |
| `agent/research.py` | Parallel scan, official-page reading, the research agent loop |
| `agent/ledger.py` | Evidence rules: quotes, figures, de-duplication, confidence |
| `agent/tools.py` | Tavily wrapper: budget, retry, duplicate queries |
| `agent/interrogate.py` | Advisor questions and the live claim check |
| `agent/readiness.py` | Report: checks, contradictions, statuses, strengths, contacts, homework |
| `agent/models.py` | Data types, the 16 checks and the status rules |
| `agent/budget.py` · `agent/llm.py` · `agent/trace.py` | Limits, structured Claude calls, and the redacted trace |
| `evals/` | Test pitches, simulated founders, metrics, runner |
| `tests/` | Unit, phase, session and headless UI tests |
| `docs/` | Design notes, the audit checklist, eval results (`plan.md` is the original build plan) |
