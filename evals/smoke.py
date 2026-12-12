"""One live session with scripted answers, printed step by step. python -m evals.smoke"""
import time

from agent.session import Session, load_keys, make_clients

PITCH = ("I want to open a Caribbean takeout restaurant on Livernois Avenue in Detroit's Avenue of Fashion. "
         "Jerk chicken plates for $14, mostly pickup and delivery. I have $40,000 saved. "
         "There's no Caribbean food on Livernois.")
ANSWERS = ["We'll have better food and good Instagram marketing.",
           "I haven't looked into permits yet, I figured the landlord handles that.",
           "I think we can sell 100 plates a day."]

load_keys()
t0 = time.time()
s = Session(*make_clients())
s.start(PITCH, on_event=lambda m: print("  ", m))
print(f"\n--- research done in {time.time() - t0:.0f}s, {len(s.ledger.evidence)} findings, coverage {s.ledger.coverage()}")
for a in ANSWERS:
    print(f"\nQ{s.turns[-1].round}: {s.turns[-1].question}  cites={s.turns[-1].cites}")
    s.answer(a)
    print(f"A: {a}")
for ar in s.report.areas:
    print(f"\n{ar.area}: {ar.status} ({ar.met}/{ar.total}), evidence {ar.evidence_strength}")
    for c in ar.checks:
        print(f"   {'Y' if c.met else 'n'} {c.check} {c.cites} {c.note}")
print("\nGaps:", *s.report.top_gaps, sep="\n - ")
print("\nContacts:", *[f"{c.name} -> {c.url}" for c in s.report.contacts], sep="\n - ")
print(f"\nTotal {time.time() - t0:.0f}s. Trace: {s.tracer.path}")
