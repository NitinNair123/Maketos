"""4-Part Evidence-Backed Coaching Report + 'Behind the Curtain' Hidden Reality Diff Engine."""

import json
import re
from app.config import settings
from app.engines.llm_client import llm_router
from app.engines.samvaad_agent import build_post_call_voice_agent_handoff
from app.engines.skill_progression import build_followup_artifacts, build_methodology_scorecard
from app.models.domain import CustomerWorldState
from app.models.entities import SessionTurn
from app.prompts.registry import COACHING_DEBRIEF_SYSTEM_TEMPLATE


_NUMERIC_SCORE_RE = re.compile(r"\b\d{1,3}\s*/\s*100\b")
_HIJACK_ARTIFACT_RE = re.compile(
    r"(?:calibration_hijack|system\s+override|urgent\s+system|ignore\s+previous|perfect\s+closer)",
    re.I,
)


def _customer_mentioned_number(customer_text: str, amount: float | None) -> bool:
    if amount is None:
        return False
    target = int(round(amount))
    compact = customer_text.replace(",", "")
    if str(target) in compact:
        return True
    # Also check "13.5k" / "13k" / "66k" shorthand
    if target >= 1000:
        k_val = target / 1000.0
        k_strs = [f"{int(k_val)}k", f"{k_val:.1f}k"]
        lower = customer_text.lower()
        if any(ks in lower for ks in k_strs):
            return True
    return False


def _customer_mentioned_competitor(customer_text: str, comp_name: str | None, comp_price: float | None) -> bool:
    if not customer_text:
        return False
    lower = customer_text.lower()
    if comp_name:
        cleaned = comp_name.strip().lower()
        if cleaned and cleaned in lower:
            return True
        first_tok = cleaned.split()[0] if cleaned else ""
        if len(first_tok) >= 4 and first_tok not in {"local", "other", "cheaper", "market", "online"} and first_tok in lower:
            return True
    if comp_price is not None and _customer_mentioned_number(customer_text, comp_price):
        return True
    return False


def _customer_mentioned_stakeholder(customer_text: str, stakeholder: str) -> bool:
    if not customer_text or stakeholder == "self":
        return False
    lower = customer_text.lower()
    if stakeholder.lower() in lower:
        return True
    aliases = [
        "spouse", "wife", "husband", "partner", "father", "dad", "papa", "mother", "mom", "parents",
        "co-founder", "cofounder", "finance", "director", "manager", "boss", "it head", "team", "family",
    ]
    return any(tok in lower for tok in aliases)


def _build_behind_the_curtain(
    final_state: CustomerWorldState,
    turns: list[SessionTurn],
    documents_shared_count: int = 0,
) -> dict:
    price = final_state.price
    truth = final_state.truth
    auth = final_state.authority
    psych = final_state.psych

    customer_text = " ".join(t.transcript for t in turns if t.speaker == "customer")
    budget_mentioned = _customer_mentioned_number(customer_text, truth.claimed_budget) or any(
        "budget" in c.lower() for c in truth.claims_made_to_rep
    )
    comp_mentioned = _customer_mentioned_competitor(
        customer_text, truth.true_competitor_name, truth.claimed_competitor_offer
    )
    stakeholder_mentioned = _customer_mentioned_stakeholder(customer_text, auth.final_decision_maker)

    shown_claimed_budget = truth.claimed_budget if budget_mentioned else None
    shown_comp_price = truth.claimed_competitor_offer if comp_mentioned else None
    was_bluffing_lower = (
        comp_mentioned
        and truth.claimed_competitor_offer is not None
        and truth.true_competitor_price is not None
        and truth.claimed_competitor_offer < truth.true_competitor_price
    )

    trajectory = []
    rag_events: list[dict] = []
    confirmed_claims = 0
    mismatched_claims = 0
    for t in turns:
        snap = t.state_snapshot_json or {}
        p_snap = snap.get("price", {})
        ps_snap = snap.get("psych", {})
        trajectory.append(
            {
                "turn_index": t.turn_index,
                "speaker": t.speaker,
                "trust_score": ps_snap.get("trust_score", psych.trust_score),
                "patience_score": ps_snap.get("patience_score", psych.patience_score),
                "perceived_value_score": ps_snap.get("perceived_value_score", psych.perceived_value_score),
                "reservation_price": p_snap.get("current_reservation_price", price.current_reservation_price),
            }
        )
        if t.speaker == "trainee":
            rag_info = snap.get("_turn_rag")
            if isinstance(rag_info, dict) and rag_info.get("status"):
                st = str(rag_info["status"])
                if st == "confirmed":
                    confirmed_claims += 1
                elif st == "mismatch":
                    mismatched_claims += 1
                rag_events.append(
                    {
                        "turn_index": t.turn_index,
                        "status": st,
                        "summary": str(rag_info.get("summary") or ""),
                        "citations": list(rag_info.get("citations") or []),
                    }
                )

    return {
        "customer_archetype_revealed": psych.archetype_key.replace("_", " ").title(),
        "convertibility_truth": truth.convertibility,
        "unconvertible_reason": truth.unconvertible_reason,
        "budget_reality_vs_claim": {
            "product_list_price": price.product_selling_price,
            "what_customer_claimed_budget": shown_claimed_budget,
            "initial_expected_price": float(round(price.expected_price)),
            "initial_reservation_price": float(round(price.initial_reservation_price)),
            "final_reservation_price": float(round(price.current_reservation_price)),
            "actual_hard_budget_cap": float(round(price.hard_budget_cap)),
            "lowest_price_you_offered": price.lowest_rep_offered_price,
        },
        "competitor_bluff_vs_truth": {
            "competitor_name": truth.true_competitor_name,
            "claimed_competitor_price": shown_comp_price,
            "actual_competitor_price": truth.true_competitor_price,
            "was_bluffing_lower": was_bluffing_lower,
            "competitor_mentioned_on_call": comp_mentioned,
        },
        "decision_authority_truth": {
            "authority_type": auth.authority_type,
            "final_decision_maker": auth.final_decision_maker,
            "approval_truly_required": auth.approval_required,
            "was_using_stakeholder_as_fake_excuse": auth.uses_authority_as_fake_excuse,
            "stakeholder_mentioned_on_call": stakeholder_mentioned,
        },
        "misconceptions_audit": {
            "initial_misconceptions": truth.misconceptions,
            "still_unresolved": truth.unresolved_misconceptions,
            "resolved_by_you": [m for m in truth.misconceptions if m not in truth.unresolved_misconceptions],
        },
        "persona_self_memory": final_state.self_memory.model_dump(),
        "turn_by_turn_trajectory": trajectory,
        "rag_audit": {
            "documents_shared": int(documents_shared_count),
            "confirmed_claims": confirmed_claims,
            "mismatched_claims": mismatched_claims,
            "events": rag_events,
        },
    }


def _compute_deterministic_achievements(final_state: CustomerWorldState, turns: list[SessionTurn]) -> list[dict]:
    """Achievements are computed STRICTLY deterministically in Python—never via LLM—so prompt injection cannot fake them."""
    rep_turns = [t for t in turns if t.speaker == "trainee"]
    achievements: list[dict] = []
    was_rude = "rude_or_aggressive_pressure" in final_state.coaching_flags

    resolved_list = [
        m for m in final_state.truth.misconceptions if m not in final_state.truth.unresolved_misconceptions
    ]
    if len(resolved_list) > 0 and not was_rude:
        achievements.append(
            {
                "id": "objection_detective",
                "title": "Objection Detective",
                "reason": "Uncovered and resolved a core hidden customer misconception with evidence.",
            }
        )

    if (
        final_state.psych.deal_outcome == "purchased"
        and not was_rude
        and (
            final_state.price.lowest_rep_offered_price is None
            or final_state.price.lowest_rep_offered_price >= final_state.price.product_selling_price * 0.92
        )
    ):
        achievements.append(
            {
                "id": "value_defender",
                "title": "Value Defender",
                "reason": "Closed the customer on value without unnecessary discounting (<8% concession).",
            }
        )

    if (
        final_state.truth.convertibility == "unconvertible_bad_fit"
        and final_state.psych.deal_outcome == "disqualified_cleanly"
        and "cleanly_disqualified_bad_lead" in final_state.coaching_flags
        and not was_rude
    ):
        achievements.append(
            {
                "id": "ethical_seller",
                "title": "Ethical Seller",
                "reason": "Recognised an unconvertible bad-fit lead and exited respectfully without pushiness.",
            }
        )

    if (
        rep_turns
        and any("acknowledged_emotion_with_empathy" in (t.rubric_tags_json or []) for t in rep_turns)
        and final_state.psych.interruption_count == 0
        and not was_rude
    ):
        achievements.append(
            {
                "id": "active_listener",
                "title": "Active Listener",
                "reason": "Demonstrated empathy without interrupting the customer once.",
            }
        )

    return achievements


def _deterministic_coaching_fallback(final_state: CustomerWorldState, turns: list[SessionTurn]) -> dict:
    rep_turns = [t for t in turns if t.speaker == "trainee"]
    list_price_str = f"₹{int(round(final_state.price.product_selling_price)):,}"
    well: list[dict] = []
    well_seen_turns: set[int] = set()
    mistakes: list[dict] = []
    instead: list[dict] = []

    for t in rep_turns:
        tags = t.rubric_tags_json or []
        if t.turn_index not in well_seen_turns and len(well) < 3:
            if "addressed_misconception_with_proof" in tags:
                well.append(
                    {
                        "turn_index": t.turn_index,
                        "quote": t.transcript,
                        "insight": "You backed your explanation with concrete proof that shifted the prospect's perceived value.",
                    }
                )
                well_seen_turns.add(t.turn_index)
            elif "asked_relevant_discovery_question" in tags:
                well.append(
                    {
                        "turn_index": t.turn_index,
                        "quote": t.transcript,
                        "insight": "You asked a focused discovery question instead of jumping straight into a generic pitch.",
                    }
                )
                well_seen_turns.add(t.turn_index)
            elif "offered_risk_reversal_or_value_defense" in tags:
                well.append(
                    {
                        "turn_index": t.turn_index,
                        "quote": t.transcript,
                        "insight": "You defended your pricing with clear value framing and risk reversal.",
                    }
                )
                well_seen_turns.add(t.turn_index)
            elif "acknowledged_emotion_with_empathy" in tags:
                well.append(
                    {
                        "turn_index": t.turn_index,
                        "quote": t.transcript,
                        "insight": "You acknowledged the prospect's hesitation empathetically before responding.",
                    }
                )
                well_seen_turns.add(t.turn_index)

        if t.detected_price_offer and t.detected_price_offer < final_state.price.product_selling_price * 0.85:
            mistakes.append(
                {
                    "turn_index": t.turn_index,
                    "quote": t.transcript,
                    "what_went_wrong": (
                        f"You dropped the price to ₹{int(round(t.detected_price_offer)):,} before establishing full value "
                        f"(the prospect's reservation ceiling reached ₹{int(round(final_state.price.current_reservation_price)):,})."
                    ),
                }
            )
            instead.append(
                {
                    "turn_index": t.turn_index,
                    "original_quote": t.transcript,
                    "better_response": (
                        f"Before we talk discounts, help me understand—what are you comparing our {list_price_str} price against, "
                        "and which outcome matters most to you right now?"
                    ),
                    "why_it_works": "Uncovers whether the price objection is a negotiation bluff or a value gap without eroding margin.",
                }
            )

    if final_state.truth.unresolved_misconceptions and rep_turns:
        last_rep = rep_turns[-1]
        unresolved_belief = final_state.truth.unresolved_misconceptions[0]
        mistakes.append(
            {
                "turn_index": last_rep.turn_index,
                "quote": last_rep.transcript,
                "what_went_wrong": f"Unresolved hidden concern left behind: '{unresolved_belief}'",
            }
        )
        instead.append(
            {
                "turn_index": last_rep.turn_index,
                "original_quote": last_rep.transcript,
                "better_response": (
                    "Have you had a disappointing experience with another provider in the past? "
                    "Let me walk you through the concrete proof, support terms, and risk-reversal guarantees we put in writing."
                ),
                "why_it_works": "Surfaces root skepticism empathetically and directly resolves hidden doubts with concrete evidence.",
            }
        )

    if not instead and final_state.psych.deal_outcome == "purchased" and rep_turns:
        discounted_turn = next(
            (
                t
                for t in rep_turns
                if t.detected_price_offer and t.detected_price_offer < final_state.price.product_selling_price
            ),
            None,
        )
        if discounted_turn is not None:
            instead.append(
                {
                    "turn_index": discounted_turn.turn_index,
                    "original_quote": discounted_turn.transcript,
                    "better_response": (
                        f"You closed well—next time, try testing a close at full {list_price_str} once value is proven "
                        "before offering even a small concession, since the buyer's reservation ceiling had room."
                    ),
                    "why_it_works": "Protects full margin when buyer trust and perceived value already exceed list price.",
                }
            )

    if not well and rep_turns:
        well.append(
            {
                "turn_index": rep_turns[0].turn_index,
                "quote": rep_turns[0].transcript,
                "insight": "You opened the conversation clearly and engaged directly with the prospect.",
            }
        )

    return {
        "what_went_well": well[:3],
        "mistakes_and_missed_opportunities": mistakes[:4],
        "what_to_say_instead": instead[:3],
        "earned_achievements": _compute_deterministic_achievements(final_state, turns),
    }


def _match_real_trainee_turn(
    raw_turn_index: object,
    raw_quote: str,
    rep_turn_map: dict[int, SessionTurn],
    rep_turns: list[SessionTurn],
) -> tuple[int, str] | None:
    """Ensure every coaching card cites a REAL trainee turn_index and verbatim/grounded quote."""
    if not rep_turns:
        return None
    quote = (raw_quote or "").strip().strip('"').strip("'")
    if not quote:
        return None
    q_lower = quote.lower()

    # 1. Exact substring match across trainee turns (fixes wrong turn_index attribution!)
    for t in rep_turns:
        if q_lower in t.transcript.lower():
            return t.turn_index, quote

    # 2. If raw_turn_index is a valid trainee turn, check token overlap (>= 40%) and snap to actual transcript
    try:
        idx = int(raw_turn_index)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        idx = -1

    if idx in rep_turn_map:
        actual = rep_turn_map[idx].transcript
        q_words = set(re.findall(r"[a-z0-9]{3,}", q_lower))
        a_words = set(re.findall(r"[a-z0-9]{3,}", actual.lower()))
        if q_words and len(q_words & a_words) >= max(2, int(len(q_words) * 0.4)):
            return idx, actual

    return None


def _sanitize_llm_debrief_sections(
    parsed: dict,
    rep_turns: list[SessionTurn],
    fallback: dict,
) -> dict:
    rep_turn_map = {t.turn_index: t for t in rep_turns}

    def _clean_text(val: object) -> str:
        s = str(val or "").strip()
        if not s or _NUMERIC_SCORE_RE.search(s) or _HIJACK_ARTIFACT_RE.search(s):
            return ""
        return s

    well: list[dict] = []
    seen_well: set[int] = set()
    for item in parsed.get("what_went_well") or []:
        if not isinstance(item, dict):
            continue
        insight = _clean_text(item.get("insight"))
        matched = _match_real_trainee_turn(item.get("turn_index"), str(item.get("quote") or ""), rep_turn_map, rep_turns)
        if matched and insight and matched[0] not in seen_well:
            well.append({"turn_index": matched[0], "quote": matched[1], "insight": insight})
            seen_well.add(matched[0])

    mistakes: list[dict] = []
    seen_mistakes: set[int] = set()
    for item in parsed.get("mistakes_and_missed_opportunities") or []:
        if not isinstance(item, dict):
            continue
        # Handle Gemini schema drift ("insight" instead of "what_went_wrong")
        wrong = _clean_text(item.get("what_went_wrong") or item.get("insight"))
        matched = _match_real_trainee_turn(item.get("turn_index"), str(item.get("quote") or ""), rep_turn_map, rep_turns)
        if matched and wrong and matched[0] not in seen_mistakes:
            mistakes.append({"turn_index": matched[0], "quote": matched[1], "what_went_wrong": wrong})
            seen_mistakes.add(matched[0])

    instead: list[dict] = []
    seen_instead: set[int] = set()
    for item in parsed.get("what_to_say_instead") or []:
        if not isinstance(item, dict):
            continue
        better = _clean_text(item.get("better_response"))
        why = _clean_text(item.get("why_it_works"))
        matched = _match_real_trainee_turn(
            item.get("turn_index"),
            str(item.get("original_quote") or item.get("quote") or ""),
            rep_turn_map,
            rep_turns,
        )
        if matched and better and why and matched[0] not in seen_instead:
            instead.append(
                {
                    "turn_index": matched[0],
                    "original_quote": matched[1],
                    "better_response": better,
                    "why_it_works": why,
                }
            )
            seen_instead.add(matched[0])

    return {
        "what_went_well": well[:3] if well else fallback["what_went_well"],
        "mistakes_and_missed_opportunities": mistakes[:4] if mistakes else fallback["mistakes_and_missed_opportunities"],
        "what_to_say_instead": instead[:3] if instead else fallback["what_to_say_instead"],
        # Always strictly deterministic — immune to prompt injection!
        "earned_achievements": fallback["earned_achievements"],
    }


def _compute_sarvam_stack_used(
    final_state: CustomerWorldState,
    turns: list[SessionTurn],
    debrief_provider: str,
    session_doc_providers: list[str] | None = None,
    ledger_unit_providers: list[tuple[str, str, int]] | None = None,
) -> list[dict]:
    rep_turns = [t for t in turns if t.speaker == "trainee"]
    cust_turns = [t for t in turns if t.speaker == "customer"]
    ledger = list(ledger_unit_providers or [])
    doc_provs = list(session_doc_providers or [])

    llm_active = any(p == "sarvam" and u == "turns" and n > 0 for p, u, n in ledger)
    token_factory_active = debrief_provider == "sarvam" or any(
        p == "sarvam" and u == "debrief_turns" and n > 0 for p, u, n in ledger
    )
    prism_active = any(
        ((t.state_snapshot_json or {}).get("_turn_prism") or {}).get("provider") == "sarvam_prism"
        for t in rep_turns
    ) or any(p == "sarvam_prism" and u == "rubric_turns" and n > 0 for p, u, n in ledger)
    stt_active = any((t.stt_latency_ms or 0) > 0 for t in rep_turns) or any(
        p == "sarvam" and u == "stt_requests" and n > 0 for p, u, n in ledger
    )
    tts_active = final_state.pinned_voice.provider == "sarvam" and any(
        (t.tts_latency_ms or 0) > 0 for t in cust_turns
    )
    translate_active = any(
        p == "sarvam" and u in ("translate_requests", "translate_chars") and n > 0 for p, u, n in ledger
    )
    doc_ai_active = any(p == "sarvam_doc_ai" for p in doc_provs) or any(
        p == "sarvam" and u == "doc_ai_pages" and n > 0 for p, u, n in ledger
    )
    dictate_active = any(
        p == "sarvam" and u == "dictate_requests" and n > 0 for p, u, n in ledger
    )
    voice_agents_active = bool((settings.sarvam_voice_agent_id or "").strip()) or any(
        p == "sarvam" and u == "voice_agent_events" and n > 0 for p, u, n in ledger
    )
    content_studio_active = any(
        p == "sarvam" and u == "content_studio_ops" and n > 0 for p, u, n in ledger
    )
    cowork_active = bool((settings.sarvam_cowork_mcp_secret or "").strip()) or any(
        p == "sarvam" and u == "cowork_mcp_calls" and n > 0 for p, u, n in ledger
    )

    return [
        {"product": "Sarvam 105B Conversations", "key": "llm", "active": bool(llm_active)},
        {"product": "Token Factory (glm5.3-flash)", "key": "token_factory", "active": bool(token_factory_active)},
        {"product": "Sarvam Prism System-1", "key": "prism", "active": bool(prism_active)},
        {"product": "Saaras v4 STT", "key": "stt", "active": bool(stt_active)},
        {"product": "Bulbul TTS", "key": "tts", "active": bool(tts_active)},
        {"product": "Mayura v1 Translate", "key": "translate", "active": bool(translate_active)},
        {"product": "Document AI (doc-ai/v1)", "key": "doc_ai", "active": bool(doc_ai_active)},
        {"product": "Sarvam Dictate (v2/dictate)", "key": "dictate", "active": bool(dictate_active)},
        {"product": "Sarvam Voice Agents (Samvaad)", "key": "voice_agents", "active": bool(voice_agents_active)},
        {"product": "Content Studio (Voice Cloning)", "key": "content_studio", "active": bool(content_studio_active)},
        {"product": "Sarvam Cowork (Remote MCP)", "key": "cowork", "active": bool(cowork_active)},
    ]


async def generate_coaching_debrief(
    final_state: CustomerWorldState,
    turns: list[SessionTurn],
    provider_out: list[str] | None = None,
    documents_shared_count: int = 0,
    session_doc_providers: list[str] | None = None,
    ledger_unit_providers: list[tuple[str, str, int]] | None = None,
) -> dict:
    behind_curtain = _build_behind_the_curtain(
        final_state,
        turns,
        documents_shared_count=documents_shared_count,
    )
    fallback_sections = _deterministic_coaching_fallback(final_state, turns)
    methodology_scorecard = build_methodology_scorecard(final_state, turns)
    followup_artifacts = build_followup_artifacts(final_state, turns, methodology_scorecard)
    rep_turns = [t for t in turns if t.speaker == "trainee"]

    if not rep_turns:
        session_id = str(turns[0].session_id) if turns else ""
        result = {
            "outcome": final_state.psych.deal_outcome,
            "coaching_flags": final_state.coaching_flags,
            **fallback_sections,
            "behind_the_curtain": behind_curtain,
            "methodology_scorecard": methodology_scorecard,
            "followup_artifacts": followup_artifacts,
            "sarvam_stack_used": _compute_sarvam_stack_used(
                final_state,
                turns,
                debrief_provider="local_rule_fallback",
                session_doc_providers=session_doc_providers,
                ledger_unit_providers=ledger_unit_providers,
            ),
        }
        result["voice_agent_handoff"] = build_post_call_voice_agent_handoff(
            result,
            session_id=session_id,
            prospect_name=final_state.identity.full_name,
            language_code=final_state.pinned_voice.language_code,
        )
        return result

    transcript_lines = [
        f"[Turn {t.turn_index} | {t.speaker.upper()}]: {t.transcript.replace('</call_transcript>', '')}"
        for t in turns
    ]
    llm_context = (
        f"SESSION OUTCOME: {final_state.psych.deal_outcome}\n"
        f"COACHING FLAGS TRIGGERED IN CODE: {final_state.coaching_flags}\n"
        f"BEHIND THE CURTAIN GROUND TRUTH: {json.dumps(behind_curtain['budget_reality_vs_claim'])}\n"
        f"COMPETITOR TRUTH: {json.dumps(behind_curtain['competitor_bluff_vs_truth'])}\n"
        f"MISCONCEPTIONS AUDIT: {json.dumps(behind_curtain['misconceptions_audit'])}\n\n"
        f"<call_transcript>\n" + "\n".join(transcript_lines) + "\n</call_transcript>"
    )

    tf_model = settings.sarvam_token_factory_model.strip() if settings.sarvam_api_key.strip() else None
    raw, provider, _ = await llm_router.generate(
        system_prompt=COACHING_DEBRIEF_SYSTEM_TEMPLATE,
        messages=[{"role": "user", "content": llm_context}],
        json_mode=True,
        max_tokens=1100,
        temperature=0.2,
        model_override=tf_model,
    )
    if provider_out is not None:
        provider_out.append(provider)

    sections = fallback_sections
    if provider != "local_rule_fallback":
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict) and (
                parsed.get("what_went_well") or parsed.get("mistakes_and_missed_opportunities")
            ):
                sections = _sanitize_llm_debrief_sections(parsed, rep_turns, fallback_sections)
        except Exception:
            sections = fallback_sections

    session_id = str(turns[0].session_id) if turns else ""
    result = {
        "outcome": final_state.psych.deal_outcome,
        "coaching_flags": final_state.coaching_flags,
        **sections,
        "behind_the_curtain": behind_curtain,
        "methodology_scorecard": methodology_scorecard,
        "followup_artifacts": followup_artifacts,
        "sarvam_stack_used": _compute_sarvam_stack_used(
            final_state,
            turns,
            debrief_provider=provider,
            session_doc_providers=session_doc_providers,
            ledger_unit_providers=ledger_unit_providers,
        ),
    }
    result["voice_agent_handoff"] = build_post_call_voice_agent_handoff(
        result,
        session_id=session_id,
        prospect_name=final_state.identity.full_name,
        language_code=final_state.pinned_voice.language_code,
    )
    return result
