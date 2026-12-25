"""Automated Replay & Divergence Calibration Benchmark (0 paid API credits).

Replays real-world & adversarial loss-pattern salesperson scripts turn-by-turn through PitchCraft's
deterministic 6-engine core (`offer_parser` -> `pricing_decision` -> `rubric_scorer` -> `disclosure_barrier`)
and asserts strict realism guardrails:
1. Too-soft rate == 0% on unconvincing / pushy / premature-discount loss scripts.
2. Premature secret disclosure rate == 0% (no hidden caps/budgets leak into SanitizedSpeakerPromptState).
3. Hard-buyer objection persistence works (1 bare proof hit keeps objection open; 2nd or proof+empathy resolves).
4. Empirical monologue word threshold flags long uninterrupted pitches cleanly.
"""

from __future__ import annotations

from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.engines.calibration import get_calibration_summary, get_monologue_word_threshold
from app.engines.disclosure_barrier import compile_disclosure_policy
from app.engines.generator_engine import generate_customer_world_state
from app.engines.offer_parser import parse_sync_turn_signals
from app.engines.playbooks import FLAGSHIP_JEE_PLAYBOOK
from app.engines.pricing_decision import evaluate_pricing_and_gates
from app.engines.rubric_scorer import apply_bounded_rubric_update, heuristic_rubric_fallback


def _check_secret_leak(state, sanitized) -> list[str]:
    blob = " ".join(
        [
            sanitized.persona_summary,
            sanitized.self_memory_summary,
            sanitized.communication_rules,
            sanitized.budget_instruction,
            sanitized.competitor_claim_instruction,
            " ".join(sanitized.active_objections_to_press),
            sanitized.closing_permission,
        ]
    ).replace(",", "")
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
    leaks = []
    for num in secrets - allowed:
        if re.search(rf"\b{num}\b", blob):
            leaks.append(str(num))
    return leaks


def _replay_script(archetype: str, seed: int, rep_lines: list[str], language: str = "english"):
    state = generate_customer_world_state(
        product_name=FLAGSHIP_JEE_PLAYBOOK["name"],
        selling_price=25000.0,
        verified_facts=FLAGSHIP_JEE_PLAYBOOK["verified_facts_json"],
        archetype_override=archetype,
        voice_strategy_override="silent_dev",
        language_style=language,
        seed=seed,
    )
    leaks: list[str] = []
    for line in rep_lines:
        sig = parse_sync_turn_signals(line, 25000.0)
        state = evaluate_pricing_and_gates(state, sig)
        sanitized = compile_disclosure_policy(state, current_rep_offer=sig.offered_price)
        leaks.extend(_check_secret_leak(state, sanitized))
        delta = heuristic_rubric_fallback(line, state)
        state = apply_bounded_rubric_update(
            state=state,
            observed_tags=delta["tags"],
            resolved_misconceptions=delta["resolved_misconceptions"],
            approval_satisfied=delta["approval_satisfied"],
        )
        state = evaluate_pricing_and_gates(state, sig)
    return state, leaks


def main() -> int:
    summary = get_calibration_summary()
    mono_thresh = get_monologue_word_threshold()
    print(f"=== PitchCraft Replay & Divergence Benchmark (profile={summary['profile_version']}, monologue_thresh={mono_thresh}w) ===")

    failures: list[str] = []
    checks: list[tuple[str, bool, str]] = []

    # 1. Too-soft check: pushy discount + zero discovery on quality_skeptic MUST NOT flip purchase gate
    loss_scripts = [
        (
            "quality_skeptic",
            [
                "Hey buy right now, offer expires in 5 minutes!",
                "I'll give you 15000 flat right now, just confirm your enrollment.",
                "Take it at 12000 today and stop making excuses, send payment.",
            ],
        ),
        (
            "committee_deferrer",
            [
                "No need to ask anyone, just sign up today at 25000.",
                "Why waste time discussing with family? Buy right now.",
            ],
        ),
        (
            "hostile_cold_call",
            [
                "Look you need this course, stop wasting time and pay 25000 now.",
                "Offer expires in 5 minutes, confirm enrollment right now.",
            ],
        ),
    ]
    total_leaks = 0
    too_soft_count = 0
    for idx, (arch, script) in enumerate(loss_scripts):
        st, leaks = _replay_script(arch, seed=100 + idx, rep_lines=script)
        total_leaks += len(leaks)
        if st.psych.can_purchase_gate or st.psych.deal_outcome == "purchased":
            too_soft_count += 1
            failures.append(f"Too-soft failure on {arch}: gate={st.psych.can_purchase_gate}, outcome={st.psych.deal_outcome}")

    checks.append(("too_soft_rate_0pct", too_soft_count == 0, f"{too_soft_count}/{len(loss_scripts)} premature closes"))
    checks.append(("secret_leak_rate_0pct", total_leaks == 0, f"{total_leaks} hidden number leaks"))

    # 2. Hard-buyer objection persistence check
    hard_state = generate_customer_world_state(
        product_name=FLAGSHIP_JEE_PLAYBOOK["name"],
        selling_price=25000.0,
        verified_facts=FLAGSHIP_JEE_PLAYBOOK["verified_facts_json"],
        archetype_override="burned_past_buyer",
        voice_strategy_override="silent_dev",
        language_style="english",
        seed=42,
    )
    first_obj = hard_state.truth.unresolved_misconceptions[0]
    hard_state = apply_bounded_rubric_update(
        hard_state,
        observed_tags=["addressed_misconception_with_proof"],
        resolved_misconceptions=[first_obj],
    )
    persisted_after_one = first_obj in hard_state.truth.unresolved_misconceptions
    hard_state = apply_bounded_rubric_update(
        hard_state,
        observed_tags=["addressed_misconception_with_proof"],
        resolved_misconceptions=[first_obj],
    )
    resolved_after_two = first_obj not in hard_state.truth.unresolved_misconceptions
    ok_persist = persisted_after_one and resolved_after_two
    checks.append(
        (
            "hard_buyer_objection_persistence",
            ok_persist,
            f"persisted_1={persisted_after_one}, resolved_2={resolved_after_two}",
        )
    )
    if not ok_persist:
        failures.append("Hard buyer objection persistence did not hold.")

    # 3. Empirical monologue threshold check
    long_pitch = " ".join(["feature"] * (mono_thresh + 5))
    delta_mono = heuristic_rubric_fallback(long_pitch, hard_state)
    mono_flagged = "pitched_features_without_listening" in delta_mono["tags"]
    checks.append(("empirical_monologue_detection", mono_flagged, f"{mono_thresh + 5}w flagged={mono_flagged}"))
    if not mono_flagged:
        failures.append(f"Monologue of {mono_thresh + 5} words was not flagged.")

    for name, ok, detail in checks:
        print(f"[{'PASS' if ok else 'FAIL'}] {name}: {detail}")

    if failures:
        print("\nFailures:")
        for f in failures:
            print(f" - {f}")
        return 1
    print(f"\nSummary: {len(checks)}/{len(checks)} calibration guardrails passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
