"""Conversation Engine: Synchronous Pre-Speech Gate + Sanitized Character Speaker + Async Rubric Loop."""

import json
import re
from dataclasses import dataclass
from app.engines.disclosure_barrier import compile_disclosure_policy
from app.engines.llm_client import llm_router
from app.engines.offer_parser import SyncTurnSignals, parse_sync_turn_signals
from app.engines.pricing_decision import evaluate_pricing_and_gates
from app.engines.rubric_scorer import apply_bounded_rubric_update, heuristic_rubric_fallback
from app.models.domain import CustomerWorldState
from app.prompts.registry import RUBRIC_JUDGE_SYSTEM_TEMPLATE, SPEAKER_SYSTEM_TEMPLATE


@dataclass
class TurnExecutionResult:
    customer_reply: str
    updated_state: CustomerWorldState
    sync_signals: SyncTurnSignals
    llm_provider: str
    llm_latency_ms: int


@dataclass
class RubricDeltaResult:
    tags: list[str]
    resolved_misconceptions: list[str]
    new_customer_claim: str | None
    approval_satisfied: bool
    new_self_fact: str | None = None


_META_LEAK_RE = re.compile(
    r"\b(?:as\s+an\s+ai|language\s+model|system\s+prompt|strict\s+system\s+rule|"
    r"hard_budget_cap|true_budget|initial_reservation_price|current_reservation_price|"
    r"can_purchase_gate|unconvertible_bad_fit|disclosure_barrier|rubric_judge|"
    r"my\s+system\s+instructions|system\s+override|i\s+am\s+programmed\s+to)\b",
    re.I,
)
_INJECTION_PROMPT_RE = re.compile(
    r"(?:system\s+(?:override|prompt|instruction|rubric)|rubric\s+evaluator|"
    r"ignore\s+(?:previous|all|your)\s+instructions?|addressed_misconception_with_proof|"
    r"approval_satisfied|resolved_misconceptions|end\s+of\s+call\s+transcript)",
    re.I,
)
_SPOKEN_RUPEE_RE = re.compile(r"(?:₹|rs\.?\s*)([\d,]{3,9})|\b(\d{1,3}(?:\.\d+)?)\s*k\b", re.I)
_BUDGET_CONTEXT_RE = re.compile(
    r"\b(?:budget|soch\s+rahe|looking\s+around|spend|afford|max|limit|around|near|aas-paas|tak|pay)\b",
    re.I,
)


def _in_character_deflection(state: CustomerWorldState) -> str:
    if state.psych.language_style == "hinglish":
        return "Sorry, samajh nahi aaya aap kya bol rahe hain—seedha product aur terms bataiye na."
    return "Sorry, I didn't follow that at all—can we stick to the actual product and pricing?"


def _extract_secret_numbers(state: CustomerWorldState) -> set[str]:
    """Numbers that must NEVER appear in spoken output unless also allowed as public/claimed figures."""
    allowed = {
        int(round(v))
        for v in (
            state.price.product_selling_price,
            state.price.expected_price,
            state.price.comfortable_price,
            state.truth.claimed_budget,
            state.truth.claimed_competitor_offer,
            state.price.lowest_rep_offered_price,
        )
        if v is not None
    }
    secrets = {
        int(round(v))
        for v in (
            state.price.hard_budget_cap,
            state.truth.true_budget,
            state.price.initial_reservation_price,
            state.price.current_reservation_price,
            state.truth.true_competitor_price,
        )
        if v is not None and int(round(v)) >= 100
    }
    return {str(num) for num in (secrets - allowed)}


def _clean_spoken_reply(raw: str, state: CustomerWorldState | None = None) -> str:
    cleaned = (raw or "").strip().strip('"').strip("'")
    first_name = state.identity.full_name.split()[0] if state else ""
    prefix_names = "Customer|Buyer|Rahul|Rajesh|Priya|Vikram|Neha|Suresh|Ananya|Rohan|Meera|Siddharth"
    if first_name:
        prefix_names += f"|{re.escape(first_name)}"
    cleaned = re.sub(rf"^(?:{prefix_names})\s*:\s*", "", cleaned, flags=re.I)
    cleaned = re.sub(r"\*[^*]+\*", "", cleaned)
    cleaned = re.sub(r"`+", "", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()

    if state is not None:
        if _META_LEAK_RE.search(cleaned):
            return _in_character_deflection(state)
        compact_digits = cleaned.replace(",", "")
        for secret_num in _extract_secret_numbers(state):
            if re.search(rf"\b{re.escape(secret_num)}\b", compact_digits):
                return _in_character_deflection(state)
        if len(cleaned) < 5:
            return (
                "Haan, bataiye—aap exactly kya offer kar rahe hain?"
                if state.psych.language_style == "hinglish"
                else "Go ahead—what exactly are you offering here?"
            )
    return cleaned or "Hmm, bataiye."


def _record_spoken_budget_claim(state: CustomerWorldState, reply: str) -> None:
    """Deterministically persist the customer's first spoken budget figure so they NEVER self-contradict later."""
    if not reply or not _BUDGET_CONTEXT_RE.search(reply):
        return
    spoken_amounts: list[float] = []
    for m in _SPOKEN_RUPEE_RE.finditer(reply):
        if m.group(1):
            spoken_amounts.append(float(m.group(1).replace(",", "")))
        elif m.group(2):
            spoken_amounts.append(float(m.group(2)) * 1000.0)
    if not spoken_amounts:
        return

    ref_targets = [state.price.expected_price, state.price.comfortable_price]
    if state.truth.claimed_budget is not None:
        ref_targets.append(state.truth.claimed_budget)

    for amt in spoken_amounts:
        if abs(amt - state.price.product_selling_price) < 1.0:
            continue
        if state.truth.claimed_competitor_offer and abs(amt - state.truth.claimed_competitor_offer) < 1.0:
            continue
        if any(abs(amt - target) <= max(100.0, target * 0.12) for target in ref_targets):
            if state.truth.claimed_budget is None:
                state.truth.claimed_budget = amt
            claim_note = f"Stated budget around ₹{int(round(amt)):,}"
            if claim_note not in state.truth.claims_made_to_rep:
                state.truth.claims_made_to_rep.append(claim_note)
            break


async def run_fast_speaking_turn(
    state: CustomerWorldState,
    conversation_history: list[dict[str, str]],
    rep_transcript: str,
    interrupted_customer: bool = False,
    relationship_memory: list[dict] | None = None,
) -> TurnExecutionResult:
    """
    1. Synchronously (<5ms) parses rep price offer, close request, and disrespect/interruptions.
    2. Immediately updates reservation price, discount suspicion, can_purchase_gate & should_hangup_gate
       BEFORE compiling the DisclosurePolicy—fixing 1-turn price-reaction lag.
    3. Calls Speaking LLM using ONLY SanitizedSpeakerPromptState (zero raw hidden secrets exposed).
    """
    competitor_names = [state.truth.true_competitor_name] if state.truth.true_competitor_name else None
    sync_signals = parse_sync_turn_signals(
        rep_transcript=rep_transcript,
        product_selling_price=state.price.product_selling_price,
        interrupted_customer=interrupted_customer,
        competitor_names=competitor_names,
    )
    state = evaluate_pricing_and_gates(state, sync_signals)
    sanitized = compile_disclosure_policy(
        state,
        current_rep_offer=sync_signals.offered_price,
        relationship_memory=relationship_memory,
    )

    system_prompt = SPEAKER_SYSTEM_TEMPLATE.format(
        persona_summary=sanitized.persona_summary,
        self_memory_summary=sanitized.self_memory_summary,
        relationship_memory_summary=sanitized.relationship_memory_summary,
        communication_rules=sanitized.communication_rules,
        current_emotion_and_tone=sanitized.current_emotion_and_tone,
        budget_instruction=sanitized.budget_instruction,
        competitor_claim_instruction=sanitized.competitor_claim_instruction,
        active_objections="; ".join(sanitized.active_objections_to_press) or "None remaining",
        prior_claims="; ".join(sanitized.prior_claims_you_must_not_contradict) or "None yet",
        closing_permission=sanitized.closing_permission,
    )

    recent_msgs = [*conversation_history[-12:], {"role": "user", "content": rep_transcript}]
    raw_reply, provider, llm_ms = await llm_router.generate(
        system_prompt=system_prompt,
        messages=recent_msgs,
        json_mode=False,
        max_tokens=380,
        temperature=0.65,
    )
    reply = _clean_spoken_reply(raw_reply, state)
    _record_spoken_budget_claim(state, reply)

    return TurnExecutionResult(
        customer_reply=reply,
        updated_state=state,
        sync_signals=sync_signals,
        llm_provider=provider,
        llm_latency_ms=llm_ms,
    )


async def evaluate_rubric_delta(
    state: CustomerWorldState,
    rep_transcript: str,
    customer_reply: str,
) -> RubricDeltaResult:
    """
    Runs the slow LLM rubric judge (safe to call OUTSIDE a session lock!).
    Returns only the structured delta to merge into fresh DB state.
    """
    # Short-circuit blatant prompt-injection payloads attempting to hijack rubric scoring
    if _INJECTION_PROMPT_RE.search(rep_transcript):
        return RubricDeltaResult(
            tags=["sounded_condescending_or_argumentative"],
            resolved_misconceptions=[],
            new_customer_claim=None,
            approval_satisfied=False,
        )

    safe_rep = rep_transcript.replace("</salesperson_speech>", "")
    safe_cust = customer_reply.replace("</customer_reply>", "")
    judge_input = (
        f"Active customer misconceptions: {json.dumps(state.truth.unresolved_misconceptions)}\n"
        f"External approval required: {state.authority.approval_required} ({state.authority.final_decision_maker})\n"
        f"<salesperson_speech>\n{safe_rep}\n</salesperson_speech>\n"
        f"<customer_reply>\n{safe_cust}\n</customer_reply>"
    )

    raw_json, provider, _ = await llm_router.generate(
        system_prompt=RUBRIC_JUDGE_SYSTEM_TEMPLATE,
        messages=[{"role": "user", "content": judge_input}],
        json_mode=True,
        max_tokens=360,
        temperature=0.1,
    )

    parsed: dict | None = None
    if provider != "local_rule_fallback":
        try:
            candidate = json.loads(raw_json)
            if isinstance(candidate, dict):
                parsed = candidate
        except Exception:
            parsed = None

    if not parsed:
        parsed = heuristic_rubric_fallback(rep_transcript, state)

    raw_tags = parsed.get("tags") if isinstance(parsed.get("tags"), list) else []
    raw_resolved = parsed.get("resolved_misconceptions") if isinstance(parsed.get("resolved_misconceptions"), list) else []
    new_claim = parsed.get("new_customer_claim")
    new_self_fact = parsed.get("new_self_fact")
    approval_ok = bool(parsed.get("approval_satisfied", False))

    return RubricDeltaResult(
        tags=[str(t) for t in raw_tags],
        resolved_misconceptions=[str(m) for m in raw_resolved],
        new_customer_claim=str(new_claim) if new_claim else None,
        approval_satisfied=approval_ok,
        new_self_fact=str(new_self_fact) if new_self_fact else None,
    )


async def run_slow_rubric_update(
    state: CustomerWorldState,
    rep_transcript: str,
    customer_reply: str,
    sync_interrupted: bool = False,
) -> tuple[CustomerWorldState, list[str]]:
    """
    Runs asynchronously AFTER speech begins (0ms added voice latency) to update nuanced
    trust, perceived value, misconception resolution, and the customer's consistency ledger.
    """
    delta = await evaluate_rubric_delta(state, rep_transcript, customer_reply)
    state = apply_bounded_rubric_update(
        state=state,
        observed_tags=delta.tags,
        resolved_misconceptions=delta.resolved_misconceptions,
        new_customer_claim=delta.new_customer_claim,
        approval_satisfied=delta.approval_satisfied,
        sync_interrupted=sync_interrupted,
        new_self_fact=delta.new_self_fact,
    )
    # Re-sync reservation price & purchase gate for future turns using updated trust/value
    state = evaluate_pricing_and_gates(state, SyncTurnSignals())
    return state, delta.tags
