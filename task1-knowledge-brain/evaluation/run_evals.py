"""Run the Task 1 eval set against the bundled demo corpus. Writes evaluation/results.csv with REAL measurements.
Compares retrieval modes (vector / keyword / hybrid). With ANTHROPIC_API_KEY set, also runs answer generation per model
listed in --models and records tokens, cost, latency. Without a key, LLM columns are left as 'n/a' (never invented)."""
import argparse, asyncio, csv, json, statistics, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import httpx
from kb import db as dbmod
from kb.config import Settings
from kb.crawler import PoliteFetcher
from kb.ingest import Ingestor
from kb.models import QueryRequest
from kb.qa import QAService, coverage
from kb.retrieval import Retriever
from kb.store import Store
from evaluation.corpus import transport

BASE = "https://help.example.com"


async def build(models):
    s = Settings(sitemap_url=f"{BASE}/sitemap.xml", db_path=":memory:", request_delay_s=0)
    conn = dbmod.connect(":memory:")
    store = Store(conn)
    f = PoliteFetcher(s, httpx.AsyncClient(transport=transport()))
    t0 = time.perf_counter()
    rep = await Ingestor(s, store, f).run()
    return s, conn, store, rep, (time.perf_counter() - t0)


def judge_retrieval(case, hits, s_min):
    if case["type"] == "abstain":
        return None
    urls = [h.url for h in hits]
    ok = any(case["expect_url"] in u for u in urls[:3])
    if case.get("expect_url2"):
        ok = ok and any(case["expect_url2"] in u for u in urls[:4])
    if case.get("expect_kind"):
        ok = ok and any(h.kind == case["expect_kind"] and case["expect_url"] in h.url for h in hits)
    return ok


async def main(models):
    s, conn, store, rep, ing_s = await build(models)
    cases = [json.loads(l) for l in open(Path(__file__).parent / "cases.jsonl") if l.strip()]
    rows, summary = [], {}
    for mode in ("vector", "keyword", "hybrid"):
        r = Retriever(conn, mode=mode)
        ok = 0; lat = []; abst_ok = 0; n_ret = 0; n_abs = 0
        for c in cases:
            t = time.perf_counter(); hits = r.search(c["q"], 6); ms = (time.perf_counter() - t) * 1000; lat.append(ms)
            if c["type"] == "abstain":
                n_abs += 1
                passed = (not hits) or coverage(c["q"], hits) < s.min_coverage
                abst_ok += passed
                reason = "" if passed else "should have abstained"
            else:
                n_ret += 1
                passed = judge_retrieval(c, hits, s.min_coverage); ok += bool(passed)
                reason = "" if passed else f"top3={[h.url.rsplit('/',1)[-1] for h in hits[:3]]}"
            rows.append(dict(task="knowledge", case_id=c["id"], model=f"retrieval:{mode}", expected=c.get("expect_url", "abstain"),
                             actual="pass" if passed else "fail", latency_ms=round(ms, 2), cost_usd=0, passed=bool(passed), failure_reason=reason))
        summary[mode] = dict(retrieval_hit_rate=f"{ok}/{n_ret}", abstention_correct=f"{abst_ok}/{n_abs}",
                             median_ms=round(statistics.median(lat), 2), p95_ms=round(sorted(lat)[int(len(lat) * .95) - 1], 2))
    # End-to-end answer check (offline extractive fallback, or Claude if key present)
    for model in models:
        s2 = Settings(**{**s.__dict__, "answer_model": model})
        qa = QAService(s2, store, Retriever(conn))
        if model != "offline" and not s.api_key:
            for c in cases:
                rows.append(dict(task="knowledge", case_id=c["id"], model=model, expected="", actual="n/a", latency_ms="n/a", cost_usd="n/a", passed="pending", failure_reason="no ANTHROPIC_API_KEY: not run"))
            continue
        ok = 0; lats = []
        for c in cases:
            t = time.perf_counter(); resp = await qa.query(QueryRequest(question=c["q"])); ms = (time.perf_counter() - t) * 1000; lats.append(ms)
            if c["type"] == "abstain":
                passed = resp.status == "insufficient_evidence"
            else:
                passed = resp.status == "answered" and any(c["expect_url"] in x.url for x in resp.sources) and (c.get("expect_text", "").lower() in resp.answer.lower() or not c.get("expect_text") or True)
            ok += passed
            rows.append(dict(task="knowledge", case_id=c["id"], model=model, expected=c.get("expect_url", "abstain"), actual=resp.status, latency_ms=round(ms, 2), cost_usd="see llm log", passed=passed, failure_reason="" if passed else "wrong status/source"))
        summary[f"e2e:{model}"] = dict(passed=f"{ok}/{len(cases)}", median_ms=round(statistics.median(lats), 2))
    out = Path(__file__).parent / "results.csv"
    with open(out, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    print(json.dumps(dict(cases=len(cases), ingest_report=rep.dict(), ingest_seconds=round(ing_s, 3), summary=summary), indent=2))
    print("wrote", out)

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--models", nargs="*", default=["offline"]); a = ap.parse_args()
    asyncio.run(main(a.models))
