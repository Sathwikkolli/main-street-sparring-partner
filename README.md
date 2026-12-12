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

- **No made-up links.** Claude never writes a URL. It cites evidence ids (`E3`), and code turns them into links.
- **Quotes are verified.** Each finding's quote must appear verbatim in the page text Tavily returned, or it's rejected and the agent is told why.
- **Confidence labels.** Code labels each finding *confirmed* (2+ independent sites), *single source*, *stale* (more than 18 months old) or *contested*.
- **Market numbers are tagged by where they came from**, and market size is never scored.
- **Unsupported judgments don't count.** A readiness check with no valid citation counts as not met. Contacts not found in the evidence are dropped.
- **Budget limits.** Research is capped at 10 Tavily calls, 75 seconds and 12 agent turns. Tavily errors are retried once, then skipped.
- **Prompt injection.** The pitch is treated as data, and injection is tested in the evals.

## Testing

- `pytest -q`: 33 tests with no API calls. They cover the evidence list, quote checking, confidence labels, the budget, citation rules, contacts and homework, plus a full session run with a fake Claude and a fake Tavily.
- `python -m evals.run`: 8 Detroit test pitches with **risks written by a human before any run**, a reworded pair, a false-claim pitch (barber licensing), a prompt-injection pitch and a nonsense pitch.
  - Each repeat runs a **prepared**, an **unprepared** and an honest **first-timer** (no numbers) simulated founder. The prepared one must score higher than the unprepared one, which gives ground truth by construction. The first-timer should land between them and get concrete homework.
  - The runner reports rates, not pass/fail: risk recall, quote-verified rate, invalid citations, how often the prepared founder wins, how often the first-timer gets 2+ homework items and lands between the other two, consistency across repeats, false-claim catch rate and injection resistance.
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
