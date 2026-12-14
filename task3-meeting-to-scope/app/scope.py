"""Scope agent + Proposal agent. Uncertain statements are never converted into commitments."""
from __future__ import annotations
from .models import Analysis, ChangeReport, Estimate, Facts, Requirement
from .estimate import hours_by_req

FEAS_TEXT = {
    "existing_configuration": "Achievable with an existing product setting (low cost).",
    "existing_feature_with_limitation": "Partly supported by the product; the documented limitation needs extra work.",
    "potential_custom_development": "No suitable documented capability found; custom development proposed.",
    "needs_clarification": "UNVERIFIED: product capability not yet confirmed. Not a commitment.",
}


def acceptance(r: Requirement, success: list[str]) -> list[str]:
    if r.status == "unclear":
        return ["TO BE CONFIRMED with client before acceptance criteria can be agreed."]
    out: list[str] = []
    if r.topic == "search_filters" and r.attributes:
        out.append(f"Customers can filter search results by each agreed attribute: {', '.join(r.attributes)}.")
        out += [s + " (client-stated success measure, to be confirmed)" for s in success if "filter" in s.lower()]
    elif r.topic == "mobile_menu":
        out.append("The mobile menu opens, closes and navigates to every top-level section on the agreed phone/browser list without layout errors.")
    elif r.topic == "product_comparison":
        out.append("A customer can select the agreed maximum number of products and view them side by side on desktop and mobile.")
    elif r.topic.endswith("notifications"):
        out.append("The notification is sent for the agreed trigger within the agreed time window and uses the approved template.")
    elif r.topic == "payment_integration":
        out.append("A test transaction completes end-to-end in the provider's sandbox for each agreed provider, including failure and refund callbacks.")
    else:
        out.append(f"'{r.description}' is demonstrated on a staging site and signed off by the client.")
    return out


def build_scope_md(project: str, a: Analysis, est: Estimate, version: int) -> str:
    reqs = [r for r in a.requirements if not r.removed]
    f: Facts = a.facts
    agreed = [r for r in reqs if r.status == "confirmed" and r.priority in ("must", "should")]
    optional = [r for r in reqs if r.priority == "optional" or r.status != "confirmed"]
    hrs = hours_by_req(est)
    L = [f"# Scope of Work — {project} (v{version}, DRAFT pending human approval)", ""]
    L += ["## 1. Project objective", "; ".join(f.success_criteria) or "To be confirmed with the client.", ""]
    L += ["## 2. Current problem", *(f"- {p}." for p in f.problems), ""] if f.problems else ["## 2. Current problem", "- Not stated by the client.", ""]
    L += ["## 3. Agreed requirements (confirmed by the client)"]
    L += [f"- **{r.id}** [{r.priority}] {r.description}" + (f" ({', '.join(r.attributes)})" if r.attributes else "") + f" — source: {r.refs[0].meeting_id} {r.refs[0].timestamp}" for r in agreed] or ["- None yet."]
    L += ["", "## 4. Proposed solution"]
    for r in reqs:
        fe = r.feasibility.classification if r.feasibility else "needs_clarification"
        L.append(f"- **{r.id}** {r.description}: {FEAS_TEXT[fe]} (~{hrs.get(r.id, 0)} expected h)")
    L += ["", "## 5. Deliverables"] + [f"- {r.id}: {r.description}" for r in agreed] + ["", "## 6. Explicit exclusions"]
    L += [f"- {r.id} {r.description}: excluded until confirmed ({'optional' if r.priority == 'optional' else 'unclear'})." for r in optional] or ["- None identified."]
    L += ["- Anything not listed in section 3 is out of scope and will be quoted separately.", "", "## 7. Assumptions and dependencies"]
    deps = [f"- {r.id}: {d}" for r in reqs for d in r.dependencies]
    L += deps or ["- None identified."]
    L += [f"- Estimates assume the baseline task templates in the estimate (human-calibrated).", "", "## 8. Acceptance criteria"]
    for r in reqs:
        for c in acceptance(r, f.success_criteria):
            L.append(f"- {r.id}: {c}")
    L += ["", "## 9. Client responsibilities"] + [f"- {x}." for x in f.client_responsibilities] + (["- None stated."] if not f.client_responsibilities else [])
    L += ["", "## 10. Open questions and risks"] + [f"- {q}" for q in f.open_questions]
    if f.deadline:
        L.append(f"- Client-requested date: {f.deadline} (feasibility vs. {est.total_expected} expected hours to be confirmed).")
    if not f.budget:
        L.append("- Budget not stated.")
    if any(r.feasibility and r.feasibility.classification == "needs_clarification" for r in reqs):
        L.append("- Some requirements have UNVERIFIED product capability; estimates may change.")
    return "\n".join(L)


def build_proposal_md(project: str, a: Analysis, est: Estimate, version: int, change: ChangeReport | None = None) -> str:
    reqs = [r for r in a.requirements if not r.removed]
    f = a.facts
    hrs = hours_by_req(est)
    cfg = [r for r in reqs if r.feasibility and r.feasibility.classification == "existing_configuration"]
    L = [f"# Proposal — {project} (v{version}, DRAFT: not for the client until approved)", "", "## Executive summary",
         f"We propose {len([r for r in reqs if r.priority != 'optional'])} core work items and {len([r for r in reqs if r.priority == 'optional'])} optional items. "
         f"Expected effort: **{est.total_expected} hours** (range {est.total_low}–{est.total_high} before buffer). "
         + (f"{len(cfg)} item(s) may be solved with existing product settings, which lowers cost." if cfg else ""), "",
         "## Client problem and proposed solution"] + [f"- {p}." for p in f.problems] + [""]
    L += ["## Scope and deliverables"] + [f"- {r.id} {r.description} [{r.priority}{'; to be clarified' if r.status == 'unclear' else ''}]" for r in reqs]
    L += ["", "## Timeline and milestones", f"- Client-requested date: {f.deadline or 'not stated'}.", "- A delivery plan with milestones will be confirmed after scope approval; no delivery date is promised in this draft.", "",
          "## Estimated effort and pricing assumptions", "| Item | Expected hours |", "|---|---|"]
    L += [f"| {r.id} {r.description[:60]} | {hrs.get(r.id, 0)} |" for r in reqs]
    L += [f"| **Total incl. {est.risk_buffer_pct:g}% risk buffer** | **{est.total_expected}** |", "",
          f"Indicative price at {est.hourly_rate:g} {est.currency}/h: {est.indicative_price_expected} {est.currency} (excl. taxes). This is an estimate, not a fixed quote; rate, currency and taxes are configurable.",
          f"Client budget: {f.budget or 'not stated'}."]
    if f.budget:
        L.append("Note: compare the indicative price with the stated budget before sending.")
    L += ["", "## Client responsibilities"] + [f"- {x}." for x in f.client_responsibilities] + ["", "## Exclusions and dependencies"]
    L += [f"- {r.id}: {d}" for r in reqs for d in r.dependencies] or ["- None identified."]
    L += ["- Items marked optional or 'to be clarified' are excluded until confirmed.", "", "## Risks and open questions"] + [f"- {q}" for q in f.open_questions]
    if change:
        L += ["", "## Changes since the approved scope"] + [f"- {c.kind.upper()} {c.requirement_id}: {c.summary}" + (" — needs additional quotation" if c.needs_quote else "") for c in change.changes if c.kind != "unchanged"]
        L += [f"- Effort moved from {change.hours_before} h to {change.hours_after} h."] + [f"- {x}" for x in change.fact_changes]
    L += ["", "## Approval and next steps", "1. Review and confirm the scope above.", "2. We confirm the delivery plan and sign off the quote.", "3. Work starts after written approval."]
    return "\n".join(L)
