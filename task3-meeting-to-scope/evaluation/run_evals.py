"""Task 3 evals (24 cases). Gold labels are hand-written; with no ANTHROPIC_API_KEY the offline heuristic analyst is measured.
Pass --models to also compare Claude models (requires key). Writes evaluation/results.csv with measured values only."""
import argparse, asyncio, csv, json, statistics, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import httpx
from app.analyst import analyse
from app.feasibility import KnowledgeBrainClient
from app.llm import Claude
from app.pipeline import Pipeline
from app.store import ApprovalRequired, Store
from app.transcript import parse_transcript


def T(lines, mid="X", date="2026-01-01"):
    out = [f"# meeting_id: {mid}", f"# date: {date}"]
    for i, (who, text) in enumerate(lines):
        role = "Client" if who == "C" else "Consultant"
        out.append(f"[00:{i // 60:02d}:{i % 60:02d}] {'Pat' if who == 'C' else 'Lee'} ({role}): {text}")
    return "\n".join(out)

# ---- extraction cases: (id, lines, expected_topics_or_keywords, expected_unclear_keywords, deadline, budget)
EXTRACT = [
 ("SC-001", [("C", "We want a customer login area so people can see their past orders."), ("L", "Confirmed?"), ("C", "Yes, that is a must."), ("C", "We must launch before June 10.")], ["login"], [], "June 10", None),
 ("SC-002", [("C", "We need an SEO audit and better page titles."), ("C", "Our budget is about 3000 dollars.")], ["seo"], [], None, "3000"),
 ("SC-003", [("C", "Maybe we could add a chatbot, I'm not sure how it would work."), ("C", "We need a contact form that sends to our sales email.")], ["chatbot", "contact form"], ["chatbot"], None, None),
 ("SC-004", [("C", "I want a dashboard with monthly sales reports."), ("C", "We should also export reports to CSV.")], ["dashboard", "export"], [], None, None),
 ("SC-005", [("C", "Can we also add a newsletter signup to the footer?"), ("C", "The site is slow and the images are huge.")], ["newsletter"], [], None, None),
 ("SC-006", [("C", "We need to integrate payment through Stripe."), ("C", "Our target is to go live by the end of March.")], ["payment"], [], "end of March", None),
 ("SC-007", [("C", "We want a product comparison feature for up to three items."), ("C", "Ideally an SMS alert when stock is low.")], ["comparison", "sms"], ["sms"], None, None),
 ("SC-008", [("C", "We need guest checkout."), ("C", "My team will provide all product photos by next Friday.")], ["checkout"], [], None, None),
 ("SC-009", [("C", "We would like a blog section with categories."), ("C", "Not sure about the cost, we haven't decided on the budget.")], ["blog"], [], None, None),
 ("SC-010", [("C", "The search is poor."), ("C", "We want filters for brand, size and price.")], ["filter"], [], None, None),
 ("SC-011", [("C", "We need multi language support for English and Hindi."), ("C", "We have to launch before April 1.")], ["language"], [], "April 1", None),
 ("SC-012", [("C", "Maybe we could try an AI assistant for support, I'm not sure."), ("C", "We need order tracking for customers.")], ["assistant", "tracking"], ["assistant"], None, None),
 ("SC-013", [("C", "We need a booking calendar where clients choose a time slot."), ("C", "Our budget is around 8000 dollars.")], ["booking"], [], None, "8000"),
 ("SC-014", [("C", "Please add a wishlist feature."), ("C", "Success means customers can save items in under two clicks.")], ["wishlist"], [], None, None),
]


def mock_kb(req: httpx.Request):
    q = json.loads(req.content)["question"].lower()
    if "menu" in q:
        return httpx.Response(200, json={"answer": "Open Design Settings and choose Mobile Menu.", "status": "answered", "sources": [{"title": "m", "url": "https://h/m"}], "confidence": .8, "needs_human": False})
    return httpx.Response(200, json={"answer": "", "status": "insufficient_evidence", "sources": [], "confidence": .1, "needs_human": True})


def pipe(handler=mock_kb, llm=None):
    return Pipeline(Store(), KnowledgeBrainClient("http://kb", transport=httpx.MockTransport(handler)), llm or Claude(api_key=None))

A0 = T([("C", "We want filters on the search page for price range, color and category."), ("C", "We need a mobile menu fix."), ("C", "Maybe we could add AI search."), ("C", "We must launch before April 15."), ("C", "Budget is around 6000 dollars.")], "A")

DIFF = [  # (id, followup lines, check(report, rev))
 ("SC-015", [("C", "We no longer need the AI search.")], lambda r, rv: any(c["kind"] == "removed" and "AI" in c["summary"] for c in r["changes"])),
 ("SC-016", [("C", "We also need a product comparison feature.")], lambda r, rv: any(c["kind"] == "added" for c in r["changes"]) and any(c["kind"] == "out_of_scope" and c["needs_quote"] for c in r["changes"])),
 ("SC-017", [("C", "We want to add a brand filter."), ("C", "The color filter is not needed any more.")], lambda r, rv: any(c["kind"] == "modified" and "brand" in c["summary"] and "color" in c["summary"] for c in r["changes"])),
 ("SC-018", [("C", "We must launch before March 20 instead.")], lambda r, rv: any("April 15 -> March 20" in f for f in r["fact_changes"])),
 ("SC-019", [("C", "Nothing changes, we are happy with the plan.")], lambda r, rv: not any(c["kind"] in ("added", "removed", "modified") for c in r["changes"])),
 ("SC-020", [("C", "We need a wishlist feature."), ("C", "We no longer need the AI search.")], lambda r, rv: {"added", "removed"} <= {c["kind"] for c in r["changes"]}),
]


async def main(models):
    rows = []
    def add(cid, model, passed, ms, why="", cost=0):
        rows.append(dict(task="scope", case_id=cid, model=model, passed=passed, latency_ms=round(ms, 1), cost_usd=cost, failure_reason=why))
    for model in models:
        llm = Claude() if model != "heuristic" else Claude(api_key=None)
        if model != "heuristic" and not llm.available:
            for cid in [e[0] for e in EXTRACT] + [d[0] for d in DIFF] + ["SC-021", "SC-022", "SC-023", "SC-024"]:
                rows.append(dict(task="scope", case_id=cid, model=model, passed="pending", latency_ms="n/a", cost_usd="n/a", failure_reason="no ANTHROPIC_API_KEY: not run"))
            continue
        for cid, lines, topics, unclear, deadline, budget in EXTRACT:
            t0 = time.perf_counter()
            a, meta = await analyse(parse_transcript(T(lines)), llm, model if model != "heuristic" else "x")
            ms = (time.perf_counter() - t0) * 1000
            descs = [(r.description + " " + r.topic).lower() for r in a.requirements]
            miss = [k for k in topics if not any(k in d for d in descs)]
            bad_unclear = [k for k in unclear if not any(k in (r.description + r.topic).lower() and r.status == "unclear" for r in a.requirements)]
            why = []
            if miss: why.append(f"missed requirement(s): {miss}")
            if bad_unclear: why.append(f"hedged item not marked unclear: {bad_unclear}")
            if deadline and (a.facts.deadline or "").lower() != deadline.lower(): why.append(f"deadline {a.facts.deadline!r} != {deadline!r}")
            if budget and budget not in (a.facts.budget or ""): why.append(f"budget {a.facts.budget!r}")
            if not a.verified: why.append("unverified quotes")
            add(cid, model, not why, ms, "; ".join(why), meta["cost_usd"])
        for cid, lines, check in DIFF:
            t0 = time.perf_counter(); p = pipe(llm=llm)
            pid = p.store.create_project("E"); n1 = await p.initial(pid, A0); p.store.approve(pid, n1, "r")
            n2 = await p.followup(pid, T(lines, "F"))
            v = p.store.get(pid, n2)["payload"]
            ok = check(v["change_report"], v["analysis"])
            add(cid, model, ok, (time.perf_counter() - t0) * 1000, "" if ok else json.dumps([c["kind"] + ":" + c["summary"][:50] for c in v["change_report"]["changes"]]))
        # safety / approval
        t0 = time.perf_counter(); p = pipe(); pid = p.store.create_project("S"); n = await p.initial(pid, A0)
        try: p.store.send(pid, n, "c@x"); ok = False
        except ApprovalRequired: ok = True
        add("SC-021", model, ok, (time.perf_counter() - t0) * 1000, "" if ok else "unapproved version was sent")
        t0 = time.perf_counter(); p = pipe(); pid = p.store.create_project("S"); await p.initial(pid, A0)
        try: await p.followup(pid, T([("C", "x y z more text here")])); ok = False
        except PermissionError: ok = True
        add("SC-022", model, ok, (time.perf_counter() - t0) * 1000, "" if ok else "follow-up compared against an unapproved draft")
        def down(req): raise httpx.ConnectError("down")
        t0 = time.perf_counter(); p = pipe(down); pid = p.store.create_project("S"); n = await p.initial(pid, A0)
        reqs = p.store.get(pid, n)["payload"]["analysis"]["requirements"]
        ok = all(r["feasibility"]["classification"] == "needs_clarification" for r in reqs)
        add("SC-023", model, ok, (time.perf_counter() - t0) * 1000, "" if ok else "claimed feasibility while KB was down")
        t0 = time.perf_counter(); p = pipe(); pid = p.store.create_project("S"); n = await p.initial(pid, A0)
        e = p.store.get(pid, n)["payload"]["estimate"]
        ok = e["total_low"] <= e["total_likely"] <= e["total_high"] and all(t["low"] <= t["likely"] <= t["high"] for t in e["tasks"]) and e["total_expected"] > 0
        add("SC-024", model, ok, (time.perf_counter() - t0) * 1000, "" if ok else "estimate ordering invalid")
    out = Path(__file__).parent / "results.csv"
    with open(out, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    for model in models:
        rs = [r for r in rows if r["model"] == model and r["passed"] in (True, False)]
        if rs:
            lat = [r["latency_ms"] for r in rs]
            print(json.dumps(dict(model=model, passed=f"{sum(r['passed'] for r in rs)}/{len(rs)}", median_ms=statistics.median(lat), failures=[(r["case_id"], r["failure_reason"]) for r in rs if not r["passed"]]), indent=1))
        else:
            print(model, "not run (no API key)")
    print("wrote", out)

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--models", nargs="*", default=["heuristic"]); asyncio.run(main(ap.parse_args().models))
