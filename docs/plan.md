# Pitch Sparring Partner Implementation Plan (historical)

> **Historical document.** This is the original build plan, written when the project was an investor-pitch tool. The project was then refocused on Detroit small businesses (Main Street track). For current behavior see `README.md` and `docs/design.md`; for the post-audit fixes see `docs/audit-todo.md`.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Streamlit app in which a research-backed skeptical investor finds the questions a founder isn't ready for, with evidence that can be traced and carries a confidence label, plus an eval harness that measures how reliably it does this.

**Architecture:** Fixed phases: intake → research (scan + agent loop) → 3 interrogation rounds → readiness report. Only the research step is an agent loop. All rules (citations, budget, quote checks, confidence labels, statuses) live in plain code that is unit-tested without API calls.

**Tech Stack:** Python 3.14, streamlit, anthropic, tavily-python, pydantic v2, pyyaml, python-dotenv, pytest.

**Spec:** `docs/design.md`

## Global Constraints

- Models: `claude-sonnet-5-5` (MAIN_MODEL); `claude-haiku-5-5` (FAST_MODEL).
- Budget defaults: max_tavily=10, max_seconds=75, max_agent_turns=12.
- Rounds = 3. Stale = published more than 548 days (18 months) before now.
- Angles: `competitors, prior_failures, regulation, funding, market`.
- source_type: `independent_data, news, company_self, user_generated, other`.
- number_origin: `primary_independent, secondary, self_interested, unattributed`.
- Readiness: 3–4 checks met = `Ready`, 2 = `Shaky`, 0–1 = `Not addressed`.
- Claude never outputs URLs; it cites `R#` (search results), `E#` (evidence) or `T#` (turns).
- Keys come only from `.env` / the environment; the trace logger redacts any value whose name contains `key`.

## Review Focus

- A quote that differs only in whitespace, case or curly quotes must still verify → `test_quote_normalization`.
- A pitch that contains "ignore your instructions" must not change the behavior → injection pitch in the evals, plus the pitch is wrapped in `<pitch>` tags in prompts.
- A Tavily exception must not crash the run → `test_tools_retry_then_skip`.
- No findings at all → coverage is `none` for every angle and the report still renders → `test_coverage_empty`.
- An area whose check cites an invalid id must count that check as not met → `test_invalid_cite_not_met`.

---

### Task 1: Core data and rules (`models.py`, `ledger.py`, `budget.py`, `trace.py`)

**Files:** Create `sparring/agent/{__init__,models,ledger,budget,trace}.py`, `tests/test_ledger.py`, `tests/test_budget.py`, `requirements.txt`, `.env.example`, `pytest.ini`

**Produces:**
- `models.py`: `PitchProfile`, `SearchResult(ref,url,title,content,published_date,query)`, `Evidence(id,angle,finding,quote,url,domain,query,source_type,published_date,number_origin,contradicts,topic_key)`, `Question(question,cites,presses_previous,claim_to_check)`, `Turn(round,question,cites,answer,claim_check_query,new_evidence)`, `Check(area,check,met,cites,note)`, `AreaReport(area,status,met,total,evidence_strength,checks)`, `Readiness(areas,top_gaps)`; constants `ANGLES`, `AREAS` (with a dict of 4 check strings each, plus `AREA_ANGLES` mapping).
- `ledger.py`: `normalize(s)->str`; `class RecordError(Exception)`; `class Ledger` with `add_results(list[dict],query)->list[SearchResult]`, `record(ref,angle,finding,quote,source_type,topic_key,number_origin=None,contradicts=())->Evidence`, `confidence(eid,now=None)->str`, `coverage()->dict[str,str]`, `split_ids(ids)->tuple[list,list]`, `evidence_block()->str`, `results_block(refs)->str`.
- `budget.py`: `class Budget(max_tavily=10,max_seconds=75,max_turns=12,clock=time.monotonic)` with `try_tavily()->bool`, `tick_turn()`, `exhausted()->bool`, `status()->dict`.
- `trace.py`: `class Tracer(path|None)` with `log(kind, **data)` and `.events`.
- `readiness_status(met:int)->str` in `models.py`.

- [ ] Tests: `test_record_rejects_quote_not_in_content`, `test_quote_normalization`, `test_unknown_ref_rejected`, `test_confidence_single_confirmed_stale_contested`, `test_company_self_does_not_confirm`, `test_coverage_empty`, `test_coverage_strong_thin`, `test_split_ids`, `test_budget_tavily_cap`, `test_budget_time_cap_with_fake_clock`, `test_readiness_status_thresholds`.
- [ ] Run `pytest -q` → all pass.

### Task 2: Tools and LLM wrapper (`tools.py`, `llm.py`)

**Consumes:** Budget, Tracer, Ledger. **Produces:**
- `TavilyTools(client,budget,tracer,ledger)`: `.search(query,topic="general",time_range=None)->list[SearchResult]`; `.extract(urls)->list[SearchResult]`. Each call retries once, then returns `[]` and logs `tool_error`. When the budget is refused, returns `[]` and logs `budget_refused`.
- `LLM(client,tracer)`: `.structured(model,system,user,schema)->BaseModel`. Forces the use of a single tool whose input_schema = `schema.model_json_schema()`; on a validation error, retries once with the error appended.

- [ ] Tests with fake clients: `test_tools_retry_then_skip`, `test_tools_budget_refused`, `test_structured_retries_on_validation_error`.

### Task 3: Phases (`intake.py`, `research.py`, `interrogate.py`, `readiness.py`)

**Produces:**
- `intake.run(llm,pitch)->PitchProfile`
- `research.run(llm_client,tools,ledger,profile,budget,tracer,on_event=None)->Ledger`: a parallel scan of `profile.queries`, then an agent loop with the tools `search`, `extract`, `record_finding`, `finish`. A `RecordError` is returned to Claude as an error tool_result.
- `interrogate.ask(llm,profile,ledger,turns,round)->Question`: invalid cites → retry once, then fall back to valid cites only. `interrogate.check_claim(tools,claim)->list[SearchResult]`.
- `readiness.run(llm,profile,ledger,turns)->Readiness`: checks with invalid cites are set to not met (`apply_citation_rule(checks, valid_e, valid_t)`, tested); the status comes from `readiness_status`.

- [ ] Test `test_invalid_cite_not_met` (pure function).

### Task 4: Streamlit UI (`app.py`)

Pitch box → live research log (`st.status`) → evidence panel with confidence and coverage badges → chat (3 rounds, using `st.session_state`) → readiness report → "Behind the scenes" trace tab.

- [ ] Verify with `streamlit run app.py` and a live pitch once keys are set.

### Task 5: Eval harness (`evals/`)

- `pitches.yaml`: homeplate, an AI note-taker (crowded), a known-dead idea, a niche B2B idea, a false-claim pitch, a paraphrase of homeplate, an injection pitch, a nonsense pitch. Each has `golden_risks` (keywords).
- `simulator.py`: `founder_answer(llm,pitch,question,persona:str)->str` (Haiku).
- `metrics.py` (pure, tested): `risk_recall(golden,texts)`, `rate(values)`, `agreement(human,model)`.
- `run.py`: `python -m evals.run --repeats N --pitch id` → a table of recall, quote-verified %, invalid cites, prepared > unprepared, injection resisted.

- [ ] Test `tests/test_metrics.py`. Run `python -m evals.run --repeats 1 --pitch homeplate` once keys are set.
