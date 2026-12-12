# 🥊 Main Street Sparring Partner

**Track: Main Street · Detroit**

Before a Detroit founder signs a lease and spends their savings, a tough local advisor researches their block **live with Tavily**. It grills them on what they would miss (nearby competitors, local businesses that closed, permits, startup costs), then shows how ready they are, area by area, and **who to call next**.

## The local problem

People opening a first business in Detroit often learn about permits, licensing timelines, nearby competition and build-out costs **after** they've signed a lease. Consultants cost money, and generic chatbots can't see what's on Livernois today. This tool gives them a free, evidence-backed practice meeting first.

## Demo flow

1. Describe the business, for example: *"Caribbean takeout on Livernois Ave, $14 plates, $40k saved."*
2. **Live research.** The screen shows each Tavily search and every finding the agent records, with source links.
3. **Three tough questions.** Each one cites local evidence, and claims the founder makes can be checked live mid-conversation. First-time founders aren't expected to have numbers: when money or demand comes up, the advisor brings a rough estimate built from the research (every input labeled as evidence or assumption) and asks the founder to react to one input. "I don't know yet" is accepted as honest and turned into homework, not pressed again.
4. **"Ready to open?" report.** Four areas (Competition, Permits & compliance, Local customers & market, Money), each with 4 observable checks, plus a short list of what to do before signing a lease, **homework** (each number the founder didn't have yet and a low-cost way to find it), and **who to call**: city offices and programs found in the research, each linked to its source.

## How Claude and Tavily are used

| Step | Claude | Tavily |
|---|---|---|
| Intake | Structured extraction: business, location, the founder's claims, one search query per angle | — |
| Research | **An agent loop.** Records findings, decides which risky angle to dig into, decides when to stop | `search` (parallel scan of 5 local angles), `search` and `extract` on demand |
| Advisor | One cited question per round, phrased to match how confident the evidence is | A live check of the founder's claims |
| Report | Judges each check against the transcript and evidence | — |

## Trust: enforced by code, not by prompts

- **No made-up links.** Claude cites evidence ids (`E3`), and code turns them into links. Any link or URL Claude writes itself is stripped before display, and all model text is HTML-escaped.
- **Quotes are verified.** Each quote must appear verbatim in the page text Tavily returned, or it's rejected and the agent is told why. The evidence panel shows the quote first; the finding is a summary under it.
- **Findings can't add figures.** Every amount, percentage, year or phone number in a finding must appear in the source, or the finding is rejected.
- **Confidence labels.** Code labels each finding *confirmed* (2+ independent news or data sites, never unattributed numbers), *single source*, *undated*, *stale* (more than 18 months old) or *contested*. Closure and funding searches use Tavily's news topic so results carry dates.
- **No duplicates.** One ref per page, repeated quotes rejected, near-duplicate searches refused without spending budget.
- **Unsupported judgments don't count.** A "met" check needs a valid citation, and if it rests only on the conversation it must quote the founder's answer word for word. A contact is kept only if the cited source names it; a phone number only if the source lists it.
- **Fair report.** Areas the advisor never raised show *Not asked yet*, not a failure; a plan that may break a local rule can't show *Ready*; the report starts with what the founder already has going for them, and can be downloaded as Markdown.
- **Budget limits.** Research is capped at 10 Tavily calls, 75 seconds and 12 agent turns. Tavily errors are retried once, then skipped. Prompt caching cuts the research loop's repeated input.
- **Errors and keys.** Founders see a friendly message, never a traceback; keys are stripped of stray whitespace and never appear on screen or in traces.
- **Prompt injection.** The pitch, answers and search results are treated as data, and injection is tested in the evals.

## Testing

- `pytest -q`: 63 tests with no API calls, run on every push by GitHub Actions. They cover the evidence list, quote and figure checking, de-duplication, confidence labels, link stripping and HTML escaping, the budget, citation rules, contacts, the claim check, the report statuses, a full session with a fake Claude and a fake Tavily, and **headless UI tests** of the Streamlit app (full meeting, friendly errors, missing keys). `docs/audit-todo.md` maps each test to the audit item it covers.
- `python -m evals.run`: 8 Detroit test pitches with **risks written by a human before any run**, a reworded pair, a false-claim pitch (barber licensing), a prompt-injection pitch and a nonsense pitch.
  - Each repeat researches the pitch **once**, then forks the session for five simulated founders: **prepared**, **unprepared**, honest **first-timer**, **confident but wrong** and **terse but correct**. Everyone faces the same evidence, so score differences come from the founder, not research luck. Personas are written from the founder's side, not copied from the checklist.
  - The runner reports rates, not pass/fail: risk recall on the advisor's **questions** (whole-word matching), evidence recall, the share of evidence with a known date, quote-verified rate, invalid citations, how often prepared beats unprepared, how often confident-but-wrong scores below terse-but-correct, first-timer homework, consistency, false-claim catch rate (a question must name the claim **and** cite evidence) and injection resistance (compared with the same pitch without the injected text).
- `python -m evals.run --calibrate`: measures how often the Claude grader agrees with human labels.

## Run it

```
python -m venv .venv && .venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env          # add ANTHROPIC_API_KEY and TAVILY_API_KEY
streamlit run app.py
```

## Code map

`agent/intake.py` · `agent/research.py` (the agent loop) · `agent/ledger.py` (evidence rules) · `agent/interrogate.py` · `agent/readiness.py` · `agent/session.py` · `app.py` · `evals/`

Design notes: `docs/design.md`.
