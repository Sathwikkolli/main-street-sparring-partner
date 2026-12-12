"""Main Street Sparring Partner: Streamlit UI. Run: streamlit run app.py"""
from collections import Counter

import streamlit as st

from agent.session import Session, key_problems, load_keys, make_clients, render, report_markdown, safe_error

load_keys()
st.set_page_config(page_title="Main Street Sparring Partner", page_icon="🥊", layout="wide")

CONF_BADGE = {"confirmed": "🟢 confirmed", "single_source": "🟡 single source", "undated": "⚪ undated",
              "stale": "🟠 stale", "contested": "🔴 contested"}
COV_BADGE = {"strong": "🟢 strong", "thin": "🟡 thin", "none": "⚪ none"}
STATUS_BADGE = {"Ready": "🟢 Ready", "Almost there": "🟡 Almost there", "Start here": "🔴 Start here",
                "Not asked yet": "⚪ Not asked yet"}
FRIENDLY_ERROR = ("The research service didn't respond properly, so this step didn't finish. "
                  "Nothing you typed is lost: try again in a moment.")

st.title("🥊 Main Street Sparring Partner")
st.caption("Before you sign the lease: a tough local advisor researches your block live, finds the questions "
           "you're not ready for, and tells you who to call next.")

problems = key_problems()
for level, msg in problems:
    (st.error if level == "error" else st.warning)(msg)
if any(level == "error" for level, _ in problems):
    st.stop()

s: Session | None = st.session_state.get("session")


def show_error(e: Exception, sess: Session | None) -> None:
    """Never show a traceback or a key: a plain message, plus safe details for whoever runs the app."""
    detail = safe_error(e)
    if sess is not None:
        sess.tracer.log("ui_error", error=detail)
    st.error(FRIENDLY_ERROR)
    with st.expander("Technical details"):
        st.code(detail)


def evidence_panel(sess: Session):
    cov = sess.ledger.coverage()
    st.markdown("**Research coverage**  \n" + "  \n".join(f"{a.replace('_', ' ')}: {COV_BADGE[v]}"
                                                           for a, v in cov.items()))
    if len(sess.ledger.evidence) < 3:
        st.warning("Thin evidence: fewer than 3 findings. Treat questions as weaker.")
    st.caption("Each card shows the exact words from the source. The summary under it is the advisor's reading.")
    for ev in sess.ledger.evidence.values():
        num = f" · number: {ev.number_origin}" if ev.number_origin else ""
        quote = ev.quote if len(ev.quote) <= 110 else ev.quote[:107] + "…"
        with st.expander(f"[{ev.id}] “{quote}”"):
            st.markdown(f"{CONF_BADGE[sess.ledger.confidence(ev.id)]} · {ev.source_type}{num} · "
                        f"[{ev.domain}]({ev.url}) · {ev.published_date or 'date unknown'}")
            st.markdown(f"> {render(ev.quote, sess.ledger)}")
            st.caption(f"Summary: {render(ev.finding, sess.ledger)}")


def report_section(sess: Session):
    r = sess.report
    lg = sess.ledger
    st.subheader("Ready to open?")
    st.caption("How prepared you are, area by area. Not a prediction of whether the business succeeds.")
    if r.strengths:
        st.markdown("**💪 What you already have going for you**")
        for x in r.strengths:
            st.markdown(f"- {render(x.text, lg)} <small>({', '.join(x.cites)})</small>", unsafe_allow_html=True)
    for a in r.areas:
        label = f"{STATUS_BADGE[a.status]} — {a.area} ({a.met}/{a.total} checks) · evidence: {COV_BADGE[a.evidence_strength]}"
        with st.expander(label):
            if a.status == "Not asked yet":
                st.caption("The advisor didn't get to this area in three rounds. Use the checks below as a to-do list.")
            for c in a.checks:
                st.markdown(f"{'✅' if c.met else '⬜'} {c.check}  \n"
                            f"<small>{render(c.note, lg)} {' '.join(c.cites)}</small>", unsafe_allow_html=True)
    st.markdown("**Do these before you sign a lease:**")
    for g in r.top_gaps:
        st.markdown(f"- {render(g, lg)}")
    if r.homework:
        st.markdown("**📝 Homework before you sign** (numbers you don't have yet, and how to get them)")
        for h in r.homework:
            src = f" · [source]({h.url})" if h.url else ""
            st.markdown(f"- **{render(h.item, lg)}**: {render(h.why, lg)}  \n  *How:* {render(h.how, lg)}"
                        f" <small>({', '.join(h.cites) or 'general advice'}{src})</small>",
                        unsafe_allow_html=True)
    st.markdown("**📞 Who to call next** (only offices and programs named in the research)")
    if not r.contacts:
        st.caption("No official contacts were found in the research for this idea.")
    for c in r.contacts:
        phone = f" · ☎ {render(c.phone, lg)}" if c.phone else ""
        st.markdown(f"- **[{render(c.name, lg)}]({c.url})**{phone}: {render(c.why, lg)} "
                    f"<small>({', '.join(c.cites)})</small>", unsafe_allow_html=True)
    st.download_button("⬇️ Download this report (Markdown)", report_markdown(sess),
                       file_name="ready-to-open-report.md", mime="text/markdown")


tab_spar, tab_trace = st.tabs(["Sparring", "Behind the scenes"])

with tab_spar:
    if s is None:
        pitch = st.text_area("Describe the business you want to open", height=160, key="pitch",
                             placeholder="What, where (neighborhood/street), for whom, and how it makes money. "
                                         "E.g. 'A Caribbean takeout spot on Livernois Ave in Detroit...'")
        if st.button("Start the meeting", type="primary") and pitch.strip():
            sess = Session(*make_clients())
            try:
                with st.status("Researching your market…", expanded=True) as status:
                    profile = sess.start(pitch, on_event=status.write)
                    status.update(label="Research done", state="complete", expanded=False)
            except Exception as e:  # noqa: BLE001 - any failure becomes a friendly message
                show_error(e, sess)
            else:
                if not profile.is_valid:
                    st.warning(profile.clarification)
                else:
                    st.session_state.session = sess
                    st.rerun()
    else:
        if s.profile and s.profile.location_assumed:
            st.info(f"Your pitch didn't name a place, so I researched **{s.profile.location}**. "
                    "Start a new pitch with your street or neighborhood for sharper results.")
        elif s.profile:
            st.caption(f"Researched location: {s.profile.location}")
        chat_col, ev_col = st.columns([3, 2])
        with ev_col:
            st.subheader("Evidence")
            evidence_panel(s)
        with chat_col:
            for t in s.turns:
                with st.chat_message("assistant", avatar="🧑‍💼"):
                    st.markdown(f"**Round {t.round}/3** · " + render(t.question, s.ledger))
                if t.answer:
                    with st.chat_message("user"):
                        st.markdown(t.answer)
                        if t.claim_check_query:
                            found = ", ".join(t.new_evidence) or "nothing found"
                            st.caption(f"🔎 checked your claim: “{t.claim_check_query}” → {found}")
            if not s.done:
                pending = st.session_state.pop("retry_answer", None)
                ans = st.chat_input("Your answer") or pending
                if ans:
                    try:
                        with st.spinner("The advisor is checking your answer…"):
                            s.answer(ans)
                    except Exception as e:  # noqa: BLE001
                        show_error(e, s)
                        st.session_state.retry_answer_text = ans
                    else:
                        st.rerun()
                if st.session_state.get("retry_answer_text") and st.button("Try again"):
                    st.session_state.retry_answer = st.session_state.pop("retry_answer_text")
                    st.rerun()
            else:
                report_section(s)
        if st.button("New pitch"):
            for k in ("session", "retry_answer_text", "retry_answer"):
                st.session_state.pop(k, None)
            st.rerun()

with tab_trace:
    if s is None:
        st.info("Start a pitch to see every step the agent takes.")
    else:
        ev = s.tracer.events
        kinds = Counter(e["kind"] for e in ev)
        llm = [e for e in ev if e["kind"] == "llm_call"]
        c = st.columns(6)
        c[0].metric("Claude calls", len(llm))
        c[1].metric("Tavily calls", kinds["tool_call"])
        c[2].metric("Rejected findings", sum(1 for e in ev if e["kind"] == "agent_tool" and e.get("error")
                                             and e.get("tool") == "record_finding"))
        c[3].metric("Tokens in/out", f"{sum(e.get('in_tokens') or 0 for e in llm)}/"
                                     f"{sum(e.get('out_tokens') or 0 for e in llm)}")
        c[4].metric("Cached tokens read", sum(e.get("cache_read_tokens") or 0 for e in llm))
        c[5].metric("Tool errors", kinds["tool_error"])
        st.caption(f"Trace file: {s.tracer.path.name if s.tracer.path else '(memory only)'}")
        for e in ev:
            if e["kind"] == "progress":
                continue
            st.json(e, expanded=False)
