"""Compare a follow-up meeting against the APPROVED baseline (never against an unapproved draft)."""
from __future__ import annotations
import re
from copy import deepcopy
from .models import Analysis, Change, ChangeReport, Requirement

GENERIC = {"customers", "customer", "want", "need", "also", "page", "that", "this", "with", "feature", "should", "show"}


def _stems(t: str) -> set[str]:
    return {w[:5] for w in re.findall(r"[a-z]{4,}", t.lower()) if w not in GENERIC}


def _match(new: Requirement, base: list[Requirement], used: set[str]) -> Requirement | None:
    for b in base:
        if b.id not in used and b.topic == new.topic and not new.topic.startswith("general:"):
            return b
    best, score = None, 0.0
    for b in base:
        if b.id in used:
            continue
        a, c = _stems(new.description), _stems(b.description)
        s = len(a & c) / max(1, min(len(a), len(c)))
        if s > score:
            best, score = b, s
    return best if score >= 0.5 else None


def compare(baseline: Analysis, followup: Analysis, baseline_version: int) -> tuple[Analysis, ChangeReport]:
    """Returns (revised analysis, change report). Revised requirement IDs stay stable for matched items."""
    base = [r for r in baseline.requirements if not r.removed]
    revised = {r.id: deepcopy(r) for r in baseline.requirements}
    changes: list[Change] = []
    used: set[str] = set()
    next_n = max([int(r.id.split("-")[1]) for r in baseline.requirements] + [0]) + 1

    for new in followup.requirements:
        b = _match(new, base, used)
        if b is None:
            rid = f"REQ-{next_n:03d}"; next_n += 1
            n = deepcopy(new); n.id = rid; n.estimate_status = "not_estimated"; n.feasibility = None
            revised[rid] = n
            changes.append(Change(kind="added", requirement_id=rid, summary=f"New requirement: {new.description}", detail="Not in the approved baseline.", needs_quote=True))
            changes.append(Change(kind="out_of_scope", requirement_id=rid, summary=f"'{new.description}' is outside the approved scope; quote separately.", needs_quote=True))
            continue
        used.add(b.id)
        cur = revised[b.id]
        diffs = []
        if len(new.attributes) >= 2 or (new.attributes and not b.attributes):
            final = list(new.attributes)
        else:
            final = list(dict.fromkeys(b.attributes + new.attributes))
        added = [a for a in final if a not in b.attributes]
        gone = [a for a in b.attributes if a not in final]
        if added: diffs.append(f"added: {', '.join(added)}")
        if gone: diffs.append(f"removed: {', '.join(gone)}")
        if new.priority != b.priority: diffs.append(f"priority {b.priority} -> {new.priority}")
        if new.status != b.status: diffs.append(f"status {b.status} -> {new.status}")
        cur.attributes, cur.priority, cur.status = final, new.priority, new.status
        cur.refs = cur.refs + [x for x in new.refs if all(x.quote != y.quote for y in cur.refs)]
        if diffs:
            cur.estimate_status = "needs_review"
            changes.append(Change(kind="modified", requirement_id=b.id, summary=f"{b.description}: " + "; ".join(diffs), detail="Re-estimate affected tasks.", needs_quote=bool(added)))
            if added:
                changes.append(Change(kind="out_of_scope", requirement_id=b.id, summary=f"Added attribute(s) {', '.join(added)} were not in the approved baseline; additional quotation if effort increases.", needs_quote=True))

    for rem in followup.removals:
        b = next((c for c in base if c.topic == rem.topic), None)  # exact topic first
        if b is None and not rem.topic.startswith("general:"):
            ranked = sorted(base, key=lambda c: -len(_stems(rem.description) & _stems(c.description)))
            b = ranked[0] if ranked and len(_stems(rem.description) & _stems(ranked[0].description)) >= 2 else None
        if b is None:
            changes.append(Change(kind="conflict", requirement_id="-", summary=f"Client removed '{rem.description}' but nothing matches the approved baseline.", detail="Human review needed."))
            continue
        cur = revised[b.id]
        if rem.attributes:
            keep = [a for a in cur.attributes if a not in rem.attributes]
            if len(keep) != len(cur.attributes):
                cur.attributes = keep; cur.estimate_status = "needs_review"
                if not any(c.requirement_id == b.id and c.kind == "modified" for c in changes):
                    changes.append(Change(kind="modified", requirement_id=b.id, summary=f"{b.description}: removed: {', '.join(rem.attributes)}", detail="Re-estimate affected tasks."))
                else:
                    for c in changes:
                        if c.requirement_id == b.id and c.kind == "modified" and "removed:" not in c.summary:
                            c.summary += f"; removed: {', '.join(rem.attributes)}"
        else:
            cur.removed = True
            used.add(b.id)
            changes.append(Change(kind="removed", requirement_id=b.id, summary=f"Removed from scope: {b.description}", detail="Client explicitly dropped this item; update scope and estimate."))

    mentioned = {c.requirement_id for c in changes}
    for b in base:
        if b.id not in mentioned and not revised[b.id].removed:
            changes.append(Change(kind="unchanged", requirement_id=b.id, summary=b.description))

    facts_changes = []
    bf, ff = baseline.facts, followup.facts
    if ff.deadline and ff.deadline != bf.deadline:
        facts_changes.append(f"Deadline changed: {bf.deadline or 'none'} -> {ff.deadline}. Timeline review and re-estimate required.")
        revised_deadline = ff.deadline
    else:
        revised_deadline = bf.deadline
    if ff.budget and ff.budget != bf.budget:
        facts_changes.append(f"Budget changed: {bf.budget or 'none'} -> {ff.budget}.")
    facts = deepcopy(bf)
    facts.deadline = revised_deadline
    if ff.deadline: facts.deadline_ref = ff.deadline_ref
    facts.budget = ff.budget or bf.budget
    for q in ff.open_questions:
        if q not in facts.open_questions: facts.open_questions.append(q)
    facts.client_responsibilities = list(dict.fromkeys(facts.client_responsibilities + ff.client_responsibilities))
    rev = Analysis(meeting_ids=baseline.meeting_ids + followup.meeting_ids, requirements=list(revised.values()), removals=[], facts=facts,
                   verified=baseline.verified and followup.verified, unverified_quotes=baseline.unverified_quotes + followup.unverified_quotes)
    return rev, ChangeReport(baseline_version=baseline_version, changes=changes, fact_changes=facts_changes)
