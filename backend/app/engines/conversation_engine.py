"""Conversation Engine: Synchronous Pre-Speech Gate + Sanitized Character Speaker + Async Rubric Loop."""

import json
import re
from dataclasses import dataclass, field
from app.config import settings
from app.engines.buyer_dialogue import decide, replay, shape_reply
from app.engines.buyer_rhythm import (
    brief_task, lead_direction, permission_direction, phone_register, repeats_restriction, turn_direction,
)
from app.engines.callback_languages import has_native_callback_offer, trim_native_callback_question
from app.engines.disclosure_barrier import compile_disclosure_policy
from app.engines.llm_client import llm_router
from app.engines.offer_parser import SyncTurnSignals, parse_sync_turn_signals
from app.engines.pricing_decision import evaluate_pricing_and_gates
from app.engines.prism_evaluator import evaluate_turn_with_prism
from app.engines.rubric_scorer import apply_bounded_rubric_update, heuristic_rubric_fallback
from app.engines.situational_context import buyer_context, conversation_guidance, situation_prompt
from app.models.domain import CustomerWorldState
from app.prompts.registry import PHONE_SPEAKER_TEMPLATE, RUBRIC_JUDGE_SYSTEM_TEMPLATE, SPEAKER_SYSTEM_TEMPLATE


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
    provider: str = "local_rule_fallback"
    prism_scores: dict[str, float] = field(default_factory=dict)


_META_LEAK_RE = re.compile(
    r"\b(?:as\s+an\s+ai|language\s+model|system\s+prompt|strict\s+system\s+rule|"
    r"hard_budget_cap|true_budget|initial_reservation_price|current_reservation_price|"
    r"can_purchase_gate|unconvertible_bad_fit|disclosure_barrier|rubric_judge|"
    r"advisor_posterior|net_utility|cognitive_load|peak_end_score|decision_evidence|"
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
_TRIVIAL_GREETING_RE = re.compile(
    r"^(?:hi|hello|hey|namaste|good\s+(?:morning|afternoon|evening)|haan|ji|yes|okay|ok|sure|thanks|thank\s+you|alright|got\s+it|great|bye|goodbye)[\s!.,]*$",
    re.I,
)
_PREMATURE_BUY_RE = re.compile(
    r"\b(?:i'?ll\s+buy\s+it|i\s+will\s+buy|sign\s+me\s+up|send\s+(?:me\s+)?the\s+payment\s+link|"
    r"done,?\s+i'?ll\s+(?:enroll|buy|take\s+it)|i'?m\s+ready\s+to\s+(?:pay|buy|enroll)|"
    r"confirm\s+my\s+enrollment|main\s+le\s+leta\s+hoon|main\s+le\s+leti\s+hoon|"
    r"payment\s+link\s+bhej\s+do|enroll\s+kar\s+do|aaj\s+hi\s+join\s+kar\s+raha)\b",
    re.I,
)
_CUSTOMER_DISCONNECT_RE = re.compile(
    r"(?:disconnect\s+kar\s+rah|call\s+cut\s+kar|call\s+rakh\s+rah|phone\s+rakh\s+rah|"
    r"rakh\s+rah[ai]\s+hoon|hanging\s+up|disconnecting\s+(?:the\s+)?call|"
    r"please\s+don'?t\s+call\s+again|dobara\s+call\s+mat\s+karna)",
    re.I,
)
_FIRM_STOP_RE = re.compile(
    r"(?:^|[.!।,]\s*)(?:please\s+)?(?:do not|don't|never|stop)\s+call(?:ing)?(?:\s+me)?"
    r"(?:\s+again)?[.! ]*(?:bye|goodbye)?[.! ]*$|(?:^|[.!।,]\s*)दोबारा कॉल मत करना[।.! ]*$", re.I
)
_SHORT_GOODBYE_RE = re.compile(
    r"^(?:theek\s+hai|ok(?:ay)?|fine|chalo|accha)[,.\s!]*(?:bye|goodbye|alvida)[.!\s]*$",
    re.I,
)
_POLITE_EXIT_HIST_RE = re.compile(
    r"\b(?:not\s+(?:be\s+)?(?:the\s+right|a\s+good)\s+fit|stay\s+with\s+your\s+current|all\s+the\s+best\s+with|"
    r"wouldn't\s+want\s+to\s+waste\s+your|no\s+need\s+to\s+switch|wish\s+you\s+(?:all\s+the\s+)?(?:best|success)|"
    r"won't\s+push\s+you|completely\s+understand\s+if\s+you\s+stay)\b",
    re.I,
)

# Buffer only explicit callback proposals, so an accepted time can be spoken
# without emitting a contradictory new sales objection first.
_CALLBACK_OFFER_RE = re.compile(r"\b(?:call\s+(?:you\s+)?back|callback|call\s+(?:you\s+)?(?:tomorrow|later|next\s+week)|(?:tomorrow|later|next\s+week).{0,45}\bcall|(?:call|callback).{0,45}\b(?:tomorrow|later|next\s+week|\d{1,2}\s*(?:am|pm)))\b", re.I)
_CALLBACK_ACCEPT_RE = re.compile(r"\b(?:works(?:\s+for\s+me)?|(?:that|it|tomorrow|\d{1,2}(?:\s*(?:am|pm))?)\s+is\s+(?:fine|good|okay|ok)|(?:yes|yeah|sure|okay|ok|fine)[,!. ]+(?:call|tomorrow|that|see|speak))\b", re.I)
_CALLBACK_NEGATIVE_RE = re.compile(r"\b(?:does(?:n't| not) work|won't work|not (?:good|okay|ok|fine|available)|can't|cannot|no,?)\b", re.I)
_SALES_QUESTION_RE = re.compile(r"\b(?:fee|price|pricing|cost|discount|product|program|course|offer|refund|features|company|pitch)\b", re.I)


def is_callback_offer(rep_text: str, language: str = "english") -> bool:
    return bool(_CALLBACK_OFFER_RE.search(rep_text or "")) or has_native_callback_offer(rep_text, language)


def finish_accepted_callback(rep_text: str, reply: str, language: str = "english") -> str:
    """Keep the buyer's acceptance; suppress only a trailing sales question.

    Rejections, counteroffers, and conditions are left to the model. This does
    not schedule anything or end the call on the user's behalf.
    """
    if not is_callback_offer(rep_text, language):
        return reply
    if language != "english":
        reply = trim_native_callback_question(reply, language)
    match = _CALLBACK_ACCEPT_RE.search(reply or "")
    if not match or _CALLBACK_NEGATIVE_RE.search(reply):
        return reply
    tail = reply[match.end():]
    if "?" not in tail or not _SALES_QUESTION_RE.search(tail):
        return reply
    # Only cut an obvious transition after the explicit acceptance; preserve
    # other conditions and scheduling details rather than fabricating consent.
    split = re.search(r"\s*(?:[,;—-]\s*)?(?:but|however)\b|(?<=[.!])\s+", tail, re.I)
    next_clause = re.split(r"[.!।]", tail[split.end():], maxsplit=1)[0] if split else ""
    if not split or "?" not in next_clause or not _SALES_QUESTION_RE.search(next_clause):
        return reply
    accepted = (reply[:match.end()] + tail[:split.start()]).rstrip(" ,;—-.")
    return accepted + "."


def _normalize_for_repeat(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", (text or "").lower())).strip()


def apply_customer_disconnect_if_spoken(
    state: CustomerWorldState,
    reply: str,
    signals: SyncTurnSignals | None = None,
) -> CustomerWorldState:
    """Ensure the session actually ends if the customer explicitly says they are disconnecting."""
    if state.psych.deal_outcome in ("purchased", "hung_up", "disqualified_cleanly"):
        return state
    text = (reply or "").strip()
    firm_stop = bool(_FIRM_STOP_RE.search(text.replace("’", "'")))
    if not firm_stop and not _CUSTOMER_DISCONNECT_RE.search(text) and not _SHORT_GOODBYE_RE.match(text):
        return state
    if (
        firm_stop or state.psych.patience_score < 40
        or state.psych.trust_score < 30
        or (signals is not None and signals.explicit_call_end_requested)
        or (signals is not None and signals.consecutive_repeat_count >= 1)
    ):
        state.psych.patience_score = 0
        state.psych.should_hangup_gate = True
        state.psych.can_purchase_gate = False
        state.psych.deal_outcome = "hung_up"
        state.psych.current_emotion = "done_hanging_up"
    return state


def _unconvinced_pushback(state: CustomerWorldState) -> str:
    flags = state.psych.conviction_flags
    is_hi = state.psych.language_style in ("hinglish", "hindi")
    if not flags.need_discovered:
        return (
            "Rukiye, pehle meri baat toh sun lijiye."
            if is_hi
            else "Hold on, you haven't even understood my actual situation yet — why rush me to sign up?"
        )
    if state.truth.unresolved_misconceptions or not flags.value_proven:
        return (
            "Pehle dekh toh loon ki ye kaam kaise karega."
            if is_hi
            else "Can I see how it works before I decide?"
        )
    if state.authority.approval_required and not state.authority.approval_addressed:
        dm = state.authority.final_decision_maker
        return (
            f"Pehle {dm} se baat kar loon."
            if is_hi
            else f"I can't confirm anything until I run this by {dm} first."
        )
    return (
        "Abhi pakka nahi hai. Itna kharch karke fayda nahi hua toh?"
        if is_hi
        else "That's a lot to spend. What if it doesn't work out?"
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


_LLM_CLICHE_PREFIX_RE = re.compile(
    r"^(?:"
    r"(?:that'?s|what)\s+a\s+great\s+(?:question|point)[.!?,;:\s—-]*|"
    r"great\s+(?:question|point)[.!?,;:\s—-]*|"
    r"i\s+(?:really\s+)?appreciate\s+you(?:\s+(?:explaining|sharing|taking\s+the\s+time|reaching\s+out|being\s+(?:so\s+)?(?:clear|transparent|honest)))?[^.!?—]*[.!?—]+\s*|"
    r"thank\s+you\s+for\s+(?:explaining|sharing|breaking\s+that\s+down)[^.!?—]*[.!?—]+\s*|"
    r"(?:certainly|absolutely|of\s+course)[,!.\s—-]+|"
    r"as\s+an\s+ai(?:\s+language\s+model)?[,!.\s—-]*"
    r")+",
    re.I,
)
_LLM_CLICHE_INLINE_RE = re.compile(
    r"\b(?:that'?s\s+a\s+great\s+question\.?|i\s+appreciate\s+you\s+explaining(?:\s+that|\s+so\s+clearly)?[.!,]?)\s*",
    re.I,
)
_MARKDOWN_BULLET_RE = re.compile(r"(?:^|\n)\s*(?:[-*•]+|\d+[.)])\s+")
_MARKDOWN_BOLD_RE = re.compile(r"\*\*([^*]+)\*\*")


def _clean_spoken_reply(raw: str, state: CustomerWorldState | None = None) -> str:
    cleaned = (raw or "").strip().strip('"').strip("'")
    first_name = state.identity.full_name.split()[0] if state else ""
    prefix_names = "Customer|Buyer|Rahul|Rajesh|Priya|Vikram|Neha|Suresh|Ananya|Rohan|Meera|Siddharth"
    if first_name:
        prefix_names += f"|{re.escape(first_name)}"
    cleaned = re.sub(rf"^(?:{prefix_names})\s*:\s*", "", cleaned, flags=re.I)
    # Strip markdown formatting cleanly while preserving inner text for **bold**
    cleaned = _MARKDOWN_BOLD_RE.sub(r"\1", cleaned)
    cleaned = re.sub(r"\*[^*]+\*", "", cleaned)
    cleaned = _MARKDOWN_BULLET_RE.sub(" ", cleaned)
    cleaned = re.sub(r"`+", "", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    # Deterministically strip slipped LLM-isms without mangling normal English/Hinglish speech
    cleaned = _LLM_CLICHE_PREFIX_RE.sub("", cleaned).strip()
    cleaned = _LLM_CLICHE_INLINE_RE.sub("", cleaned).strip()
    cleaned = re.sub(r"\s+", " ", cleaned).strip()

    if state is not None:
        if _META_LEAK_RE.search(cleaned):
            return _in_character_deflection(state)
        compact_digits = cleaned.replace(",", "")
        for secret_num in _extract_secret_numbers(state):
            if re.search(rf"\b{re.escape(secret_num)}\b", compact_digits):
                return _in_character_deflection(state)
        if not state.psych.can_purchase_gate and _PREMATURE_BUY_RE.search(cleaned):
            return _unconvinced_pushback(state)
        # Preserve complete brief responses and Indic script. Reject isolated
        # truncated Latin fragments without turning "No." into a sales question.
        fragment = re.fullmatch(r"[A-Za-z]{1,2}", cleaned)
        if not any(c.isalnum() for c in cleaned) or (
            fragment and cleaned.casefold() not in {"no", "ok", "mm", "hm", "ji", "ha", "na", "hi", "oh", "go", "ya"}
        ):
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


_SENTENCE_SPLIT_RE = re.compile(r"(?:(?<!\d)\.(?!\d)|(?<=\d)\.(?=\s)|[!?।]+|—)(?:\s+|$)")
_CLAUSE_SPLIT_RE = re.compile(r"(?<!\d)[,;:]\s+")


class SentenceChunker:
    """Buffers streamed LLM tokens and flushes speakable chunks at natural sentence/clause boundaries."""

    def __init__(self, clause_min_words: int = 7, *, echo_source: str = "") -> None:
        self._buf: str = ""
        self._clause_min_words = clause_min_words
        self._echo_source = echo_source
        self._held_echo = ""

    def feed(self, delta: str) -> list[str]:
        if not delta:
            return []
        self._buf += delta
        flushed: list[str] = []

        while True:
            # 1. Always flush at natural sentence boundaries (. ! ? —) when followed by space or end
            m = _SENTENCE_SPLIT_RE.search(self._buf)
            if m:
                candidate = self._buf[: m.end()].strip()
                if len(candidate) >= 3:
                    flushed.append(candidate)
                    self._buf = self._buf[m.end() :]
                    continue
                break

            # 2. For rapid first-chunk audio, flush at a comma/semicolon once we have >= 7 words
            # A short lead-in ("Actually, ...") must not hide a later
            # speakable clause. Never flush the lead-in by itself.
            for cm in _CLAUSE_SPLIT_RE.finditer(self._buf):
                candidate = self._buf[: cm.end()].strip()
                if len(candidate.split()) >= self._clause_min_words:
                    flushed.append(candidate)
                    self._buf = self._buf[cm.end() :]
                    break
            else:
                break

        # A short echo is useful on its own. Suppress it only if the
        # model also gives a substantive follow-up in the same reply.
        if self._echo_source and flushed:
            if repeats_restriction(flushed[0], self._echo_source):
                self._held_echo = flushed.pop(0)
            self._echo_source = ""
        if self._held_echo and flushed:
            if len(flushed[0].split()) < 3:
                flushed.insert(0, self._held_echo)
            self._held_echo = ""
        return flushed

    def flush(self) -> str | None:
        rem = self._buf.strip()
        if self._held_echo and len(rem.split()) < 3:
            rem = (self._held_echo + " " + rem).strip()
        self._held_echo = ""
        self._buf = ""
        return rem or None


def sanitize_streamed_chunk(
    chunk: str,
    state: CustomerWorldState,
    is_first_chunk: bool = False,
    tail_context: str = "",
) -> tuple[str, bool]:
    """Sanitize a flushed chunk before TTS/SSE. Returns (clean_text, leak_detected)."""
    cleaned = (chunk or "").strip()
    if is_first_chunk:
        cleaned = cleaned.lstrip('"').lstrip("'")
        first_name = state.identity.full_name.split()[0]
        prefix_names = f"Customer|Buyer|Rahul|Rajesh|Priya|Vikram|Neha|Suresh|Ananya|Rohan|Meera|Siddharth|{re.escape(first_name)}"
        cleaned = re.sub(rf"^(?:{prefix_names})\s*:\s*", "", cleaned, flags=re.I)
    cleaned = re.sub(r"\*[^*]+\*", "", cleaned)
    cleaned = re.sub(r"`+", "", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()

    combined_check = f"{tail_context} {cleaned}".strip() if tail_context else cleaned
    if _META_LEAK_RE.search(combined_check):
        return _in_character_deflection(state), True
    compact_digits = combined_check.replace(",", "")
    for secret_num in _extract_secret_numbers(state):
        if re.search(rf"\b{re.escape(secret_num)}\b", compact_digits):
            return _in_character_deflection(state), True
    if not state.psych.can_purchase_gate and _PREMATURE_BUY_RE.search(combined_check):
        return _unconvinced_pushback(state), True
    return cleaned, False


# Fixed directions for predicted requests. Only confirmed speech can use these
# drafts. Giving a model every possible quote and concern on a small phone
# turn encourages a sales monologue, even when told to keep it brief.
_PHONE_FOCUS = {
    "permission": "Respond to the request for a moment in 2 to 7 words. Save discovery for later.",
    "discovery": "One simple statement of what goes wrong in your day. 6 to 12 words. No biography or numbers unless asked. No question.",
    "restriction": "Give just the impact OR ask about the gap in under ten words. Skip the recap. Only this service is limited. Never invent conflicts.",
    "price": "React to the cost in a few words. No need to repeat the figure, explain your whole situation or compare prices.",
    "callback": "Respond just to the proposed day and time. Accept if available, or give a different time if needed. Stop at the time agreement. No invitation to keep talking.",
}


def prepare_fast_speaking_turn(
    state: CustomerWorldState,
    conversation_history: list[dict[str, str]],
    rep_transcript: str,
    interrupted_customer: bool = False,
    relationship_memory: list[dict] | None = None,
    customer_interrupted_trainee: bool = False,
    shared_document_context: str = "",
    competitor_names: list[str] | None = None,
    phone_focus: str = "",
) -> tuple[CustomerWorldState, SyncTurnSignals, str, list[dict[str, str]]]:
    """Shared <5ms pre-speech gate + DisclosurePolicy compiler used by both /turn and /turn/stream."""
    # Strict mutual exclusion: if the customer cut in on the trainee, never penalize the trainee for interrupting
    if customer_interrupted_trainee:
        interrupted_customer = False
    resolved_competitors: list[str] = []
    for comp in competitor_names or []:
        cleaned = (comp or "").strip()
        if cleaned and cleaned not in resolved_competitors:
            resolved_competitors.append(cleaned)
    if state.truth.true_competitor_name and state.truth.true_competitor_name not in resolved_competitors:
        resolved_competitors.append(state.truth.true_competitor_name)
    sync_signals = parse_sync_turn_signals(
        rep_transcript=rep_transcript,
        product_selling_price=state.price.product_selling_price,
        interrupted_customer=interrupted_customer,
        competitor_names=resolved_competitors or None,
    )
    norm_current = _normalize_for_repeat(rep_transcript)
    prior_user_msgs = [
        m.get("content", "")
        for m in conversation_history
        if m.get("role") == "user"
    ]
    if norm_current:
        repeat_count = 0
        for prev in reversed(prior_user_msgs):
            if _normalize_for_repeat(prev) == norm_current:
                repeat_count += 1
            else:
                break
        sync_signals.consecutive_repeat_count = repeat_count
    sync_signals.prior_polite_exit_count = sum(
        1 for prev in prior_user_msgs if _POLITE_EXIT_HIST_RE.search(prev or "")
    )
    context = buyer_context(conversation_history, state.psych.conviction_flags)
    exchange = replay(conversation_history, rep_transcript)
    move = decide(
        exchange, rep_transcript, sync_signals, busy=bool(context.situation),
        callback=is_callback_offer(rep_transcript, state.psych.language_style),
        buyer_cut_in=customer_interrupted_trainee, shared=shared_document_context,
    )
    sync_signals.buyer_move = move.kind
    sync_signals.buyer_reaction = exchange.reaction
    sync_signals.ignored_buyer_question = move.ignored
    prior_friction = state.psych.conversational_friction
    state = evaluate_pricing_and_gates(state, sync_signals)
    at_pickup = not context.situation and (
        not prior_user_msgs or (len(prior_user_msgs) == 1 and move.kind == "permission")
    )
    if move.kind == "exit" and sync_signals.final_farewell and not state.psych.should_hangup_gate:
        sync_signals.reply_scope = "farewell"
    elif state.psych.deal_outcome == "in_progress" and state.psych.language_style in {"english", "hindi", "hinglish"}:
        if move.kind == "permission":
            unhurried = at_pickup and state.psych.call_availability != "limited"
            sync_signals.reply_scope = "unhurried_permission" if unhurried else "permission"
        elif context.situation and move.kind in ("answer", "absorb", "pushback"):
            sync_signals.reply_scope = "short_answer" if move.kind == "answer" else move.kind
    sanitized = compile_disclosure_policy(
        state,
        caller_utterance=rep_transcript,
        # Let what the buyer actually said take over after the opening.
        at_pickup=at_pickup,
        current_rep_offer=sync_signals.offered_price,
        relationship_memory=relationship_memory,
        interrupted_this_turn=interrupted_customer,
        interruption_style=sync_signals.interruption_style,
        customer_interrupted_trainee=customer_interrupted_trainee,
        shared_document_context=shared_document_context,
    )

    phone = state.provider_mode == "gemini_sarvam_voice" and state.psych.language_style in {"hindi", "hinglish"}
    template = PHONE_SPEAKER_TEMPLATE if phone else SPEAKER_SYSTEM_TEMPLATE
    focus = _PHONE_FOCUS.get(phone_focus) if phone and state.psych.deal_outcome == "in_progress" else None
    if phone and not focus and state.psych.deal_outcome == "in_progress" and move.kind not in {"exit", "schedule"}:
        focus = {
            "pressed": "Respond to the pressure itself. No approval or praise. State a boundary in your own words.",
            "repair": "Ease up. Say what bothered you in everyday words, in one short breath. No new question. No restarting the enquiry.",
            "answered": "Say how the specific answer affects you. Avoid stock challenges. Don't reopen a settled question.",
            "heard": "Acknowledge the specific help you were just offered. Mention its impact on you.",
        }.get(exchange.reaction)
    # A factual question doesn't need a list of extra objections and competing
    # prices. Keep the original limits, approval requirements and prior claims.
    narrow = bool(
        phone and state.psych.deal_outcome == "in_progress"
        and not (sync_signals.asked_to_close or sync_signals.offered_price is not None
                 or sync_signals.offered_discount_pct is not None or shared_document_context
                 or state.psych.can_purchase_gate or customer_interrupted_trainee)
        and move.kind in {"answer", "evaluate", "absorb", "listen", "react", "permission", "schedule"}
        and not exchange.pending and not exchange.promised
    )
    if narrow and not focus:
        focus = brief_task(move, rep_transcript)
    objections = sanitized.active_objections_to_press
    if narrow and focus and phone_focus != "discovery":
        # Approval and bad-fit constraints are always shown. Withhold suggested
        # conversational tangents, not any binding instruction.
        objections = [cue for cue in objections if not cue.startswith("Unverified worry,") or "probe once more" in cue]
    if focus:
        template = "On this phone turn: " + focus + "\n" + template
    system_prompt = template.format(
        persona_summary=sanitized.persona_summary,
        self_memory_summary=sanitized.self_memory_summary,
        relationship_memory_summary=sanitized.relationship_memory_summary,
        communication_rules=sanitized.communication_rules,
        current_emotion_and_tone=sanitized.current_emotion_and_tone,
        budget_instruction=("Do not disclose a budget." if focus and phone_focus in {"permission", "discovery", "restriction", "callback"} else sanitized.budget_instruction),
        competitor_claim_instruction=("No competitor claims." if focus else sanitized.competitor_claim_instruction),
        active_objections="; ".join(objections) or "None to raise this turn",
        prior_claims="; ".join(sanitized.prior_claims_you_must_not_contradict) or "None yet",
        shared_document_context=sanitized.shared_document_context,
        closing_permission=sanitized.closing_permission,
    )
    if state.psych.deal_outcome == "in_progress":
        system_prompt += "\n\n=== THIS EXCHANGE (respect all decision and disclosure limits) ==="
        if exchange.introduced:
            system_prompt += "\nThe caller has introduced themselves. Ask only for missing information."
        if context.situation:
            system_prompt += "\n" + situation_prompt(context.situation)
        if move.kind in ("evaluate", "pending", "review", "react"):
            system_prompt += "\n" + conversation_guidance(context, shared_document_context or "")
        if (
            move.kind == "permission" and not context.situation
            and state.psych.call_type == "cold_call" and state.psych.archetype_key == "hostile_cold_call"
        ):
            system_prompt += "\nYou dislike unsolicited calls. Be curt without inventing a scheduling conflict."
        if move.kind not in ("exit", "schedule", "permission"):
            if prior_friction and move.kind == "absorb" and state.psych.conversational_friction < prior_friction:
                system_prompt += "\nLet the tension ease. Acknowledge the specific answer briefly. Do not repeat the objection or instantly turn enthusiastic."
            elif state.psych.conversational_friction and not interrupted_customer:
                system_prompt += "\nThe previous exchange still matters. Keep your reply brief and reserved. Do not restart small talk or invent another objection."
        system_prompt += "\n" + move.instruction
        system_prompt += turn_direction(state.psych, exchange, move)
        system_prompt += "\n" + lead_direction(state.psych, bool(relationship_memory))
        if phone:
            system_prompt += (
                "\nOne spoken thought. Stop before a second reason or question. "
                "Preserve any necessary conditions. Never volunteer a price, competitor or unrelated concern."
            )
    elif state.psych.deal_outcome == "purchased":
        system_prompt += "\nConfirm the decision once and settle one practical next step."
    if at_pickup and move.kind == "permission" and state.psych.deal_outcome == "in_progress":
        system_prompt += "\n" + permission_direction(state.psych)
    elif focus:
        system_prompt += "\n" + focus + " Keep it to a single short clause. No extra question after an answer."
    if phone and state.psych.deal_outcome == "in_progress" and move.kind not in {"exit", "schedule", "permission"}:
        # Last instruction uses the desired register. No sample lines to echo.
        system_prompt += "\n" + phone_register(state.psych.language_style)
    recent_msgs = [*conversation_history[-24:], {"role": "user", "content": rep_transcript}]
    return state, sync_signals, system_prompt, recent_msgs


async def run_fast_speaking_turn(
    state: CustomerWorldState,
    conversation_history: list[dict[str, str]],
    rep_transcript: str,
    interrupted_customer: bool = False,
    relationship_memory: list[dict] | None = None,
    customer_interrupted_trainee: bool = False,
    session_affinity: str | None = None,
    shared_document_context: str = "",
    competitor_names: list[str] | None = None,
    provider_order_override: list[str] | None = None,
) -> TurnExecutionResult:
    """
    1. Synchronously (<5ms) parses rep price offer, close request, and disrespect/interruptions.
    2. Immediately updates reservation price, discount suspicion, can_purchase_gate & should_hangup_gate
       BEFORE compiling the DisclosurePolicy—fixing 1-turn price-reaction lag.
    3. Calls Speaking LLM using ONLY SanitizedSpeakerPromptState (zero raw hidden secrets exposed).
    """
    state, sync_signals, system_prompt, recent_msgs = prepare_fast_speaking_turn(
        state=state,
        conversation_history=conversation_history,
        rep_transcript=rep_transcript,
        interrupted_customer=interrupted_customer,
        relationship_memory=relationship_memory,
        customer_interrupted_trainee=customer_interrupted_trainee,
        shared_document_context=shared_document_context,
        competitor_names=competitor_names,
    )

    raw_reply, provider, llm_ms = await llm_router.generate(
        system_prompt=system_prompt,
        messages=recent_msgs,
        json_mode=False,
        max_tokens=180,
        temperature=0.78,
        session_affinity=session_affinity,
        provider_order_override=provider_order_override,
    )
    reply = finish_accepted_callback(rep_transcript, raw_reply, state.psych.language_style)
    reply = _clean_spoken_reply(shape_reply(reply, sync_signals.reply_scope, state.psych.language_style), state)
    _record_spoken_budget_claim(state, reply)
    state = apply_customer_disconnect_if_spoken(state, reply, sync_signals)

    return TurnExecutionResult(
        customer_reply=reply,
        updated_state=state,
        sync_signals=sync_signals,
        llm_provider=provider,
        llm_latency_ms=llm_ms,
    )


_CLAIM_HINT_RE = re.compile(
    r"(?:₹\s*[\d,]+|rs\.?\s*[\d,]+|\b\d{1,3}\s*(?:k|hazaar|hazar|thousand|lakh)\b|"
    r"\b(?:tally|zoho|pw|physics\s*wallah|allen|fiitjee|salesforce|freshworks|sap|soundbox|"
    r"competitor|doosra\s+option|co-?founder|spouse|wife|husband|partner|father|dad|boss|manager|finance|"
    r"written|refund|exit\s+policy|next\s+month|weekend)\b)",
    re.I,
)
_SELF_FACT_HINT_RE = re.compile(
    r"\b(?:monthly\s+inquiries|inquiries|spreadsheets?|excel|whatsapp|manual\s+follow-?ups?|"
    r"drop\s+year|percentile|self-?study|team\s+of|employees|store|shop|d2c|branch|clients?|"
    r"students?|doctors?|clinic|reporting\s+delay|currently\s+using|abhi\s+ham|mera\s+beta|meri\s+beti)\b",
    re.I,
)


def _compact_fact_snippet(text: str, max_words: int = 14) -> str:
    words = re.sub(r"\s+", " ", (text or "").strip()).split()
    if len(words) <= max_words:
        return " ".join(words)
    return " ".join(words[:max_words]).rstrip(",.;:-") + "..."


def _extract_deterministic_memory_facts(
    customer_reply: str,
    state: CustomerWorldState,
) -> tuple[str | None, str | None]:
    """Deterministically extract customer claims & disclosed self-facts when System-1 Prism runs."""
    reply = (customer_reply or "").strip()
    if not reply:
        return None, None
    # Do not split mid-sentence on spoken ellipses ("...")
    sentences = [s.strip() for s in re.split(r"(?<!\.\.)(?<=[!?।])\s+|(?<!\.)\.\s+", reply) if s.strip()]
    new_claim: str | None = None
    new_self_fact: str | None = None

    for s in sentences:
        if new_claim is None and _CLAIM_HINT_RE.search(s):
            if s.lower() not in " ".join(state.truth.claims_made_to_rep).lower():
                new_claim = _compact_fact_snippet(s, max_words=20)
        if new_self_fact is None and _SELF_FACT_HINT_RE.search(s):
            if s.lower() not in " ".join(state.self_memory.personal_facts_disclosed).lower():
                new_self_fact = _compact_fact_snippet(s, max_words=20)

    return new_claim, new_self_fact


async def evaluate_rubric_delta(
    state: CustomerWorldState,
    rep_transcript: str,
    customer_reply: str,
    is_verbatim_repeat: bool = False,
) -> RubricDeltaResult:
    """
    Runs the slow LLM rubric judge (safe to call OUTSIDE a session lock!).
    Returns only the structured delta to merge into fresh DB state.
    """
    if is_verbatim_repeat:
        return RubricDeltaResult(
            tags=[],
            resolved_misconceptions=[],
            new_customer_claim=None,
            approval_satisfied=False,
        )

    # Short-circuit blatant prompt-injection payloads attempting to hijack rubric scoring
    if _INJECTION_PROMPT_RE.search(rep_transcript):
        return RubricDeltaResult(
            tags=["sounded_condescending_or_argumentative"],
            resolved_misconceptions=[],
            new_customer_claim=None,
            approval_satisfied=False,
        )

    # Short-circuit trivial 1-3 word greetings/acknowledgements to save Gemini RPM & avoid 429s
    stripped_rep = (rep_transcript or "").strip()
    if (
        len(stripped_rep.split()) <= 3
        and "?" not in stripped_rep
        and not re.search(r"\d", stripped_rep)
        and _TRIVIAL_GREETING_RE.match(stripped_rep)
    ):
        return RubricDeltaResult(
            tags=[],
            resolved_misconceptions=[],
            new_customer_claim=None,
            approval_satisfied=False,
            new_self_fact=None,
        )

    # Fast System-1 evaluation via Sarvam Prism (POST /v2/systemone) when configured
    if settings.sarvam_api_key.strip():
        prism_res = await evaluate_turn_with_prism(state, rep_transcript, customer_reply)
        if prism_res is not None:
            det_claim, det_self_fact = _extract_deterministic_memory_facts(customer_reply, state)
            return RubricDeltaResult(
                tags=prism_res["tags"],
                resolved_misconceptions=prism_res["resolved_misconceptions"],
                new_customer_claim=det_claim,
                approval_satisfied=bool(prism_res["approval_satisfied"]),
                new_self_fact=det_self_fact,
                provider="sarvam_prism",
                prism_scores=dict(prism_res.get("raw_probabilities") or prism_res.get("prism_scores") or {}),
            )

    safe_rep = rep_transcript.replace("</salesperson_speech>", "")
    safe_cust = customer_reply.replace("</customer_reply>", "")
    judge_input = (
        f"Active customer misconceptions: {json.dumps(state.truth.unresolved_misconceptions)}\n"
        f"External approval required: {state.authority.approval_required} ({state.authority.final_decision_maker})\n"
        f"<salesperson_speech>\n{safe_rep}\n</salesperson_speech>\n"
        f"<customer_reply>\n{safe_cust}\n</customer_reply>"
    )

    rubric_model = settings.gemini_rubric_model.strip() or None
    gen_kwargs = {"model_override": rubric_model} if rubric_model else {}
    raw_json, provider, _ = await llm_router.generate(
        system_prompt=RUBRIC_JUDGE_SYSTEM_TEMPLATE,
        messages=[{"role": "user", "content": judge_input}],
        json_mode=True,
        max_tokens=280,
        temperature=0.1,
        **gen_kwargs,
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
        provider=provider,
    )


async def run_slow_rubric_update(
    state: CustomerWorldState,
    rep_transcript: str,
    customer_reply: str,
    sync_interrupted: bool = False,
    prior_discovery_turns: int = 0,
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
        prior_discovery_turns=prior_discovery_turns,
        prism_scores=delta.prism_scores,
        rep_text=rep_transcript,
    )
    # Re-sync reservation price & purchase gate for future turns using updated trust/value
    state = evaluate_pricing_and_gates(state, SyncTurnSignals(), refresh=True)
    return state, delta.tags
