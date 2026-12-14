"""Estimation agent. Baseline task templates (hours) are CONFIGURABLE ASSUMPTIONS, not validated numbers; every estimate is marked for human review."""
from __future__ import annotations
import os
from .models import Estimate, Requirement, TaskEstimate

GENERIC = [("Requirements clarification and technical design", 2, 3, 5), ("Backend implementation", 4, 7, 12), ("Frontend implementation", 3, 5, 8), ("Automated and acceptance testing", 2, 4, 7), ("Deployment and documentation", 1, 2, 3)]
TEMPLATES: dict[str, list[tuple[str, float, float, float]]] = {
    "search_filters": [("Filter design and data-model check", 1, 2, 4), ("Filter backend (query + index)", 3, 6, 10), ("Filter UI", 3, 5, 8), ("Testing", 2, 3, 5)],
    "mobile_menu": [("Mobile menu redesign", 2, 3, 5), ("Mobile menu implementation + device testing", 3, 5, 8)],
    "mobile_performance": [("Performance audit", 2, 3, 5), ("Optimisation + verification", 3, 6, 12)],
    "ai_search": [("Discovery and approach selection", 4, 6, 10), ("Semantic search backend", 12, 20, 36), ("UI + evaluation", 6, 10, 16)],
    "product_comparison": [("Comparison data model + API", 3, 5, 8), ("Comparison UI (up to N products)", 4, 7, 11), ("Testing", 2, 3, 5)],
    "guest_checkout": [("Checkout flow redesign", 3, 5, 8), ("Guest checkout backend", 4, 7, 12), ("Testing incl. payment paths", 3, 5, 8)],
    "email_notifications": [("Notification triggers + templates", 3, 5, 8), ("Testing", 1, 2, 4)],
    "sms_notifications": [("SMS provider integration", 4, 6, 10), ("Templates, opt-in handling, testing", 3, 4, 7)],
    "payment_integration": [("Payment provider integration", 6, 10, 18), ("Webhooks + reconciliation", 3, 5, 9), ("Sandbox + end-to-end testing", 3, 5, 8)],
    "delivery_estimates": [("Courier API discovery", 2, 3, 6), ("Integration + product page display", 5, 8, 14)],
    "order_tracking": [("Order status page", 4, 6, 10), ("Testing", 1, 2, 4)],
}
CONFIG = [("Configure existing setting and verify", 0.5, 1, 2)]


def estimate(reqs: list[Requirement], rate: float | None = None, currency: str | None = None, buffer_pct: float | None = None) -> Estimate:
    rate = rate if rate is not None else float(os.getenv("HOURLY_RATE", "50"))
    currency = currency or os.getenv("CURRENCY", "USD")
    buf = buffer_pct if buffer_pct is not None else float(os.getenv("RISK_BUFFER_PCT", "15"))
    tasks: list[TaskEstimate] = []
    notes = ["Baseline task templates are assumptions to be calibrated by a senior developer; none are validated against historical delivery data."]
    optional_hours = 0.0
    for r in reqs:
        if r.removed:
            continue
        f = r.feasibility.classification if r.feasibility else "needs_clarification"
        base = TEMPLATES.get(r.topic, GENERIC)
        scale = 1 + 0.15 * max(0, len(r.attributes) - 1)
        assumptions = [f"Feasibility: {f}"]
        if f == "existing_configuration":
            rows, mult, hi = CONFIG, 1.0, 1.0
        elif f == "existing_feature_with_limitation":
            rows, mult, hi = base, 0.6 * scale, 1.0
            assumptions.append("Closing the documented limitation; assumes 60% of a full custom build.")
        elif f == "potential_custom_development":
            rows, mult, hi = base, scale, 1.0
        else:
            rows, mult, hi = base, scale, 1.5
            assumptions.append("Capability unverified: high estimate widened by 50% until a product expert confirms.")
            r.estimate_status = "needs_review"
        if r.status == "unclear":
            assumptions.append("Requirement unclear: needs client clarification before this estimate can be relied on.")
            r.estimate_status = "needs_review"
        if r.attributes:
            assumptions.append(f"Covers attributes: {', '.join(r.attributes)}")
        for name, lo, lk, h in rows:
            t = TaskEstimate(requirement_id=r.id, task=name, low=round(lo * mult, 1), likely=round(lk * mult, 1), high=round(h * mult * hi, 1), assumptions=assumptions)
            t.expected = round((t.low + 4 * t.likely + t.high) / 6, 1)
            tasks.append(t)
            if r.priority == "optional":
                optional_hours += t.expected
        if r.estimate_status == "not_estimated":
            r.estimate_status = "estimated"
    lo, lk, hi, ex = (round(sum(getattr(t, k) for t in tasks), 1) for k in ("low", "likely", "high", "expected"))
    ex_buf = round(ex * (1 + buf / 100), 1)
    if optional_hours:
        notes.append(f"{round(optional_hours, 1)} expected hours belong to OPTIONAL requirements and can be dropped to reduce cost.")
    notes.append(f"Expected hours use PERT (low + 4*likely + high)/6, plus a {buf:g}% risk buffer. Price is indicative only, not a commercial quote.")
    return Estimate(tasks=tasks, total_low=lo, total_likely=lk, total_high=hi, total_expected=ex_buf, risk_buffer_pct=buf, hourly_rate=rate, currency=currency,
                    indicative_price_expected=round(ex_buf * rate, 2), notes=notes)


def hours_by_req(est: Estimate) -> dict[str, float]:
    out: dict[str, float] = {}
    for t in est.tasks:
        out[t.requirement_id] = round(out.get(t.requirement_id, 0) + t.expected, 1)
    return out
