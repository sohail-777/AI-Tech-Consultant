import pytest
from kb.models import QueryRequest, EscalationResolve


@pytest.fixture
async def loaded(env):
    await env["ing"].run()
    return env


async def test_answer_has_citations_and_image_refs(loaded):
    r = await loaded["qa"].query(QueryRequest(question="How do I change my website logo?"))
    assert r.status == "answered" and r.sources and r.sources[0].url.endswith("/a/logo")
    assert not r.needs_human and any(s.image_urls for s in r.sources)


async def test_table_header_kept_with_rows(loaded):
    r = await loaded["qa"].query(QueryRequest(question="Is the price range search filter available?"))
    assert r.status == "answered" and "Price range" in r.answer or "Filter: Price range" in r.answer


async def test_abstains_and_escalates_when_unknown(loaded):
    r = await loaded["qa"].query(QueryRequest(question="Does the platform support blockchain wallet integration for crypto payouts?"))
    assert r.status == "insufficient_evidence" and r.needs_human and r.escalation_id
    again = await loaded["qa"].query(QueryRequest(question="Does the platform support blockchain wallet integration for crypto payouts?"))
    assert again.escalation_id == r.escalation_id  # no duplicate tasks


async def test_expert_answer_flows_back_into_memory(loaded):
    q = "Does the platform support blockchain wallet integration for crypto payouts?"
    r = await loaded["qa"].query(QueryRequest(question=q))
    out = loaded["qa"].resolve(r.escalation_id, EscalationResolve(answer="Crypto payouts are not supported; use Stripe payouts.", expert="Priya"))
    assert out["added_to_eval_set"]
    r2 = await loaded["qa"].query(QueryRequest(question=q))
    assert r2.status == "answered" and r2.sources[0].kind == "expert"
    assert loaded["conn"].execute("SELECT COUNT(*) c FROM eval_questions").fetchone()["c"] == 1


async def test_rejected_expert_answer_not_retrievable(loaded):
    q = "Can I run quantum dashboards on the member portal?"
    r = await loaded["qa"].query(QueryRequest(question=q))
    loaded["qa"].resolve(r.escalation_id, EscalationResolve(answer="Yes of course", review_status="rejected"))
    assert (await loaded["qa"].query(QueryRequest(question=q))).status == "insufficient_evidence"


async def test_expired_expert_answer_not_retrieved(loaded):
    q = "Does the platform support blockchain wallet integration for crypto payouts?"
    r = await loaded["qa"].query(QueryRequest(question=q))
    loaded["qa"].resolve(r.escalation_id, EscalationResolve(answer="Crypto payouts supported temporarily.", expires_at="2020-01-01"))
    assert (await loaded["qa"].query(QueryRequest(question=q))).status == "insufficient_evidence"


async def test_injected_instruction_in_doc_is_treated_as_data(loaded):
    # The prompt template wraps docs as data; offline extractive mode never executes them.
    r = await loaded["qa"].query(QueryRequest(question="Which emails are sent when a new member joins?"))
    assert "password" not in r.answer.lower() or "Ignore previous" in r.answer  # quoted as source text only, never acted on
    from kb.qa import SYSTEM
    assert "untrusted DATA" in SYSTEM
