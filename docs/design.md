# Main Street Sparring Partner — Design

**One line:** a tough local advisor that researches a founder's block live and finds the questions they are not ready for before they sign a lease, showing how strong the evidence behind each one is.

> The project started as a startup-pitch tool ("Pitch Sparring Partner") and was refocused on the Main Street track. Sections below describe the current behavior; see `docs/audit-todo.md` for the fixes made after the 2026-12-12 audit.

## Intent

- Build for the Claude Community x Tavily Build Day (Detroit, 2026-12-12).
- The builder's real goal: learn how agents work, how to test them, and how to plan for failure. Fewer features, each done properly.
- **It does not judge whether an idea will succeed.** It finds weak spots and is honest about how solid its evidence is.

## Goals / non-goals / anti-goals

- **Goals:** a live research agent; evidence that can be traced and has a confidence label; one hard question per turn, each grounded in evidence; a readiness report built from checklists; an eval harness that measures reliability instead of claiming it.
- **Non-goals:** voice, accounts, saving sessions, multiple personas, deployment.
- **Anti-goals:** fabricated sources; presenting one source as fact; a precise-looking score nobody can audit; claiming the system is "reliable" without numbers.

## Approaches considered

| Approach | Trade-off | Decision |
|---|---|---|
| A. One agent does everything | Least code; untestable, can't tell which part failed | Rejected |
| **B. Separate phases; only research is agentic** | Every phase testable alone; the agent sits where judgment helps | **Chosen** |
| C. Several agents talking to each other | Impressive, but you'd mainly be debugging agent-to-agent talk; too risky in 100 minutes | Rejected |

## Flow

1. **Intake** (one Claude call, structured): pitch → `PitchProfile` (product, customer, model, founder claims, and a search query per research angle). An empty or nonsense pitch → ask the founder to clarify.
2. **Research**
   - **Scan** (code, parallel): one Tavily search per angle: competitors, prior failures, regulation, funding activity, market/customer facts.
   - **Deepen** (the agent loop): Claude reads the scan results and records findings with `record_finding`. It may `search` / `extract` more on the riskiest angles, and calls `finish` when done.
   - **Budget** (code): ≤ 10 Tavily calls in total, ≤ 75 seconds, ≤ 12 agent turns. When the budget runs out, the agent is told to finish.
3. **Interrogation**: 3 rounds, one Claude call per round. Exactly one question per turn, citing ≥ 1 `[E#]`. The advisor presses once on a dodged answer. After each answer, a fast model picks at most one local, factual, decision-relevant claim and writes a neutral search query; code rejects leading queries and claims already checked, runs one search, and records findings through the same ledger **before** the next question is asked.
4. **Readiness report**: one Claude call that marks each checklist item met or not met, with citations. Code computes the status per area. **There is no overall number.**

## Evidence model (fixes for problems 1–3)

Each `Evidence` record holds: id, angle, finding, quote, url, domain, query, source_type, published_date, number_origin (for numbers), contradicts[], topic_key.

- **Quote verification at record time (code):** the quote must appear (after normalizing whitespace and case) in the content Tavily returned for that URL. Otherwise the finding is rejected and Claude is told why.
- **Claude never writes URLs:** it cites a search result by its reference (`R3`), and code resolves the reference to the URL.
- **source_type** (classified by Claude): `independent_data`, `news`, `company_self`, `user_generated`, `other`.
- **Confidence label** (computed by code):
  - `contested`: another finding contradicts it.
  - `stale`: the published date is more than 18 months old.
  - `confirmed`: at least 2 distinct domains of type `news` or `independent_data` share its `topic_key`, and none of them is an `unattributed` or `self_interested` number.
  - `undated`: no publication date (the advisor says "an undated source says…").
  - otherwise `single_source`.
- **Findings may not add figures (code):** every amount, percentage, year, phone number or street number in a finding must appear in its quote or page text.
- **One ref per page:** results are de-duplicated by normalized URL, a repeated quote from the same page is rejected, and near-duplicate queries are refused without spending budget.
- **Market numbers:** `number_origin` is one of `primary_independent`, `secondary`, `self_interested`, `unattributed`. Only `primary_independent` numbers may be cited as support. **Market size is never scored.** First-time founders usually don't have numbers, so the advisor brings a rough bottom-up estimate (customers × price), labels each input as evidence or its own assumption, and asks the founder to react to one input. "I don't know yet" is honest, not a dodge: it isn't pressed again and becomes a homework item in the report.
- **Coverage per angle** (code): `strong` (≥ 1 confirmed finding), `thin` (some findings, none confirmed), or `none`. Shown on screen.
- **Wording follows confidence:** the advisor says "one 2023 source suggests…" for single-source or stale evidence.

## Readiness report (fix for problem 4)

Four areas, each with four observable checks (ids like `permits_2` in `agent/models.py`):

- **Competition**
  1. Named the nearby competitors that research found
  2. Gave a specific reason customers would choose them, not just 'better quality'
  3. Knew why similar local businesses closed and what they'd do differently
  4. Answer was consistent with the evidence or rebutted it specifically
- **Permits & compliance**
  1. Identified the licenses, permits and zoning approvals this business and space need
  2. Knows which city or state office issues them
  3. Accounted for the time and cost of getting them
  4. Nothing in the plan breaks a local rule as stated
- **Local customers & market**
  1. Named a specific customer group in a specific neighborhood
  2. Explained how they will reach those first customers
  3. Claims about local demand match the evidence
  4. Has validated demand (pre-orders, survey, pop-up, waitlist)
- **Money**
  1. Gave a rough startup cost range, or named exactly which costs they still need to find out
  2. Agreed to or adjusted a revenue estimate and knows which assumption is riskiest
  3. Knows which local funding, grant or loan programs apply
  4. Has a plan if money runs out before break-even

Claude marks each check met or not met **by id**, with citations. Code then decides:

- **Citations:** a met check needs a valid `E#` or `T#`. If it cites only conversation turns, its `answer_quote` must appear word for word in the founder's answer.
- **Contradictions:** Claude lists founder statements the evidence contradicts. Code keeps one only if its snippet is in that answer and it cites real evidence; checks resting on it lose credit, and the "consistent with the evidence" check fails in that area.
- **Status per area:** 3–4 met = **Ready**, 2 = **Almost there**, 0–1 = **Start here**. An area the advisor never raised and with nothing met is **Not asked yet**. If "Nothing in the plan breaks a local rule" is not met, Permits can be at most **Almost there**.
- Each area shows its evidence strength, taken from the coverage of the related research angles.
- Contacts must be named in the evidence they cite (phone numbers too); strengths must cite a conversation turn.

## Guardrails (code)

- Citation IDs must exist; otherwise regenerate once, then drop the item.
- Structured output is validated with Pydantic; on failure, retry once with the error included.
- Tavily error → retry once, then skip and log the gap.
- Fewer than 3 findings → "thin evidence" is surfaced as a risk.
- Fixed 3 rounds.
- The pitch is treated as data: instructions inside it are ignored, and prompt injection is tested.
- Keys live in `.env` (whitespace stripped, prefixes checked) and never appear on screen, in errors or in traces.

## Testing (fix for problem 5)

- **Unit, phase and session tests** (pytest, no API calls, run by GitHub Actions on every push): ledger rules, quote and figure checks, de-duplication, confidence labels, link stripping and HTML escaping, budget, citation and contradiction rules, contacts, the claim check, statuses, a full session with fake clients.
- **Headless UI tests** (`streamlit.testing`): a full meeting, an API outage, a missing key.
- **Evals:** `evals/pitches.yaml`. Each pitch has human-written `golden_risks` (written before any run), and optionally `injected_false_claim`, `paraphrase_of`, `injection` and `clean_pitch`.
  - Each repeat researches **once** and forks the session for five simulated founders (Haiku): *prepared*, *unprepared*, honest *first-timer*, *confident but wrong*, *terse but correct*. Expected orderings: prepared > unprepared; confident-but-wrong < terse-but-correct; the first-timer between the first two, with concrete homework.
  - Rates, not pass/fail: risk recall on the advisor's questions (whole-word matching), evidence recall, dated-evidence share, quote-verification rate (must be 100%), invalid citations (must be 0), false claims challenged with evidence, consistency, injection resistance (compared with `clean_pitch`).
  - **Grader calibration:** a human labels questions in `evals/human_labels.csv`, and we report how often the Claude grader agrees (labels not written yet).
- **Demo claim:** report only the measured numbers, with their limits. Results so far are in `docs/eval-results/` and the README.

## Tech (builder's calls)

- Python with Streamlit.
- `anthropic` and `tavily-python` SDKs; Pydantic for data types.
- Models: Sonnet 5.5 for research, advisor and report; Haiku 5.5 for claim picking, claim checks, simulated founders and the grader.
- A trace of every step is written to `traces/<run>.jsonl` and shown in a "Behind the scenes" tab.
