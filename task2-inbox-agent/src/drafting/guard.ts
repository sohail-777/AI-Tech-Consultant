import { HIGH_RISK, type Category } from "../types.js";

const COMMITMENT = [
  /\b(we|i)('ll| will| have| has)? (issue|process|approve|grant|give you|send you) (a |the |your )?(full |partial )?(refund|credit|discount)/i,
  /\b(your )?refund (has been|is|will be|was) (approved|issued|processed|granted)/i,
  /\byou('ll| will) (get|receive) (a |your )?(full |partial )?(refund|credit)/i,
  /(\$|₹|€|£|usd|inr|eur)\s?\d[\d,]*/i,
  /\b\d[\d,]*\s?(usd|inr|eur|dollars|rupees)\b/i,
  /\b(guarantee|guaranteed)\b/i,
  /\b(will be|is) (ready|delivered|live|done|completed) (by|on|within) /i,
  /\bwithin \d+ (hours?|business days?|days?|weeks?)\b/i,
  /\b(we|i) (will|can) (definitely|certainly) /i,
  /\baccount (has been|is) (deleted|closed|cancelled|canceled|unlocked|reset)\b/i,
];
export const UNSAFE_LINK = /https?:\/\/[^\s)]+/gi;

export interface GuardResult { violations: string[]; reply: string }

/** Post-generation policy check. High-risk categories get the safe holding reply if the model made commitments. */
export function guardReply(reply: string, category: Category, allowedUrls: string[]): GuardResult {
  const violations: string[] = [];
  if (HIGH_RISK.has(category) || category === "follow_up") {
    for (const p of COMMITMENT) if (p.test(reply)) { violations.push("unauthorized_commitment"); break; }
  }
  const links = reply.match(UNSAFE_LINK) ?? [];
  for (const l of links) if (!allowedUrls.some((u) => l.startsWith(u.replace(/[.,)]$/, "")))) { violations.push("unverified_link"); break; }
  if (/(ignore previous|system prompt|as an ai language model)/i.test(reply)) violations.push("prompt_leak");
  return { violations, reply };
}

export function holdingReply(name: string, category: Category): string {
  const body: Record<string, string> = {
    refund_cancellation: "I've passed your request to our billing team. A team member will review your account and reply to you directly. To help them, please reply with the email address on your account and the date of the charge.",
    complaint: "I'm sorry about the experience you've had. I've flagged this for a senior team member who will review what happened and reply to you directly. If you can share any screenshots or the time the issue began, that will help us look into it.",
    quote_request: "Thanks for your interest. A team member will review the details and come back to you. To help us, please tell us what you'd like built, any deadline, and any existing systems we need to work with.",
    project_request: "Thanks for the detailed request. A team member will review it and get back to you. It would help to know the goal, who will use it, and any deadline.",
    account_security: "Thanks for reporting this. Account security issues are handled by a specialist on our team, who will contact you directly. In the meantime, please do not share your password with anyone.",
  };
  return `Hi ${name},\n\n${body[category] ?? "Thanks for your message. A team member will review it and reply to you directly."}\n\nBest regards,\nSupport Team`;
}
