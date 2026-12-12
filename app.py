"""Pitch Sparring Partner: Streamlit UI. Run: streamlit run app.py"""
import os
from collections import Counter

import streamlit as st

from agent.session import Session, link_cites, load_keys, make_clients

load_keys()
st.set_page_config(page_title="Main Street Sparring Partner", page_icon="🥊", layout="wide")

CONF_BADGE = {"confirmed": "🟢 confirmed", "single_source": "🟡 single source",
              "stale": "🟠 stale", "contested": "🔴 contested"}
COV_BADGE = {"strong": "🟢 strong", "thin": "🟡 thin", "none": "⚪ none"}
STATUS_BADGE = {"Ready": "🟢 Ready", "Shaky": "🟡 Shaky", "Not addressed": "🔴 Not addressed"}

st.title("🥊 Main Street Sparring Partner")
st.caption("Before you sign the lease: a tough local advisor researches your block live, finds the questions "
           "you're not ready for, and tells you who to call next.")

missing = [k for k in ("ANTHROPIC_API_KEY", "TAVILY_API_KEY") if not os.environ.get(k)]
if missing:
    st.error(f"Missing: {', '.join(missing)}. Add them to sparring/.env (see .env.example).")
    st.stop()

s: Session | None = st.session_state.get("session")


def evidence_panel(sess: Session):
    cov = sess.ledger.coverage()
    st.markdown("**Research coverage**  \n" + "  \n".join(f"{a.replace('_', ' ')}: {COV_BADGE[v]}"
                                                           for a, v in cov.items()))
    if len(sess.ledger.evidence) < 3:
        st.warning("Thin evidence: fewer than 3 findings. Treat questions as weaker.")
    for ev in sess.ledger.evidence.values():
        num = f" · number: {ev.number_origin}" if ev.number_origin else ""
        with st.expander(f"[{ev.id}] {ev.finding}"):
            st.markdown(f"{CONF_BADGE[sess.ledger.confidence(ev.id)]} · {ev.source_type}{num} · "
                        f"[{ev.domain}]({ev.url}) · {ev.published_date or 'date unknown'}")
            st.markdown(f"> {ev.quote}")


tab_spar, tab_trace = st.tabs(["Sparring", "Behind the scenes"])

with tab_spar:
    if s is None:
        pitch = st.text_area("Describe the business you want to open", height=160,
                             placeholder="What, where (neighborhood/street), for whom, and how it makes money. "
                                         "E.g. 'A Caribbean takeout spot on Livernois Ave in Detroit...'")
        if st.button("Start the meeting", type="primary") and pitch.strip():
            sess = Session(*make_clients())
            with st.status("Researching your market…", expanded=True) as status:
                profile = sess.start(pitch, on_event=status.write)
                status.update(label="Research done", state="complete", expanded=False)
            if not profile.is_valid:
                st.warning(profile.clarification)
            else:
                st.session_state.session = sess
                st.rerun()
    else:
        chat_col, ev_col = st.columns([3, 2])
        with ev_col:
            st.subheader("Evidence")
            evidence_panel(s)
        with chat_col:
            for t in s.turns:
                with st.chat_message("assistant", avatar="🧑‍💼"):
                    st.markdown(f"**Round {t.round}/3** · " + link_cites(t.question, s.ledger))
                    if t.claim_check_query:
                        st.caption(f"🔎 checked your claim: “{t.claim_check_query}” → "
                                   f"{', '.join(t.new_evidence) or 'nothing found'}")
                if t.answer:
                    with st.chat_message("user"):
                        st.markdown(t.answer)
            if not s.done:
                ans = st.chat_input("Your answer")
                if ans:
                    with st.spinner("The advisor is checking your answer…"):
                        s.answer(ans)
                    st.rerun()
            else:
                st.subheader("Ready to open?")
                st.caption("How prepared you are, area by area. Not a prediction of whether the business succeeds.")
                for a in s.report.areas:
                    with st.expander(f"{STATUS_BADGE[a.status]} — {a.area} ({a.met}/{a.total} checks) · "
                                     f"evidence: {COV_BADGE[a.evidence_strength]}"):
                        for c in a.checks:
                            st.markdown(f"{'✅' if c.met else '❌'} {c.check}  \n"
                                        f"<small>{c.note} {' '.join(c.cites)}</small>", unsafe_allow_html=True)
                st.markdown("**Do these before you sign a lease:**")
                for g in s.report.top_gaps:
                    st.markdown(f"- {link_cites(g, s.ledger)}")
                if s.report.homework:
                    st.markdown("**📝 Homework before you sign** (numbers you don't have yet, and how to get them)")
                    for h in s.report.homework:
                        src = f" · [source]({h.url})" if h.url else ""
                        st.markdown(f"- **{h.item}**: {h.why}  \n  *How:* {link_cites(h.how, s.ledger)}"
                                    f" <small>({', '.join(h.cites) or 'general advice'}{src})</small>",
                                    unsafe_allow_html=True)
                st.markdown("**📞 Who to call next** (only offices and programs found in the research)")
                if not s.report.contacts:
                    st.caption("No official contacts were found in the research for this idea.")
                for c in s.report.contacts:
                    st.markdown(f"- **[{c.name}]({c.url})**: {c.why} <small>({', '.join(c.cites)})</small>",
                                unsafe_allow_html=True)
        if st.button("New pitch"):
            del st.session_state["session"]
            st.rerun()

with tab_trace:
    if s is None:
        st.info("Start a pitch to see every step the agent takes.")
    else:
        ev = s.tracer.events
        kinds = Counter(e["kind"] for e in ev)
        llm = [e for e in ev if e["kind"] == "llm_call"]
        c = st.columns(5)
        c[0].metric("Claude calls", len(llm))
        c[1].metric("Tavily calls", kinds["tool_call"])
        c[2].metric("Rejected findings", sum(1 for e in ev if e["kind"] == "agent_tool" and e.get("error")
                                             and e.get("tool") == "record_finding"))
        c[3].metric("Tokens in/out", f"{sum(e.get('in_tokens') or 0 for e in llm)}/"
                                     f"{sum(e.get('out_tokens') or 0 for e in llm)}")
        c[4].metric("Tool errors", kinds["tool_error"])
        st.caption(f"Trace file: {s.tracer.path.name if s.tracer.path else '(memory only)'}")
        for e in ev:
            if e["kind"] == "progress":
                continue
            st.json(e, expanded=False)
