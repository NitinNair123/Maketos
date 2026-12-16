"""CLI Runner for Zero-Voice-Credit Automated Salesperson Adversary Suite."""

import argparse
import asyncio
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.engines.adversary_bot import run_all_adversary_scenarios


async def main() -> None:
    parser = argparse.ArgumentParser(description="Run zero-voice-credit automated adversary tests")
    parser.add_argument("--runs", type=int, default=3, help="Number of randomized seed sweeps")
    args = parser.parse_args()

    total = 0
    failed = 0
    print(f"=== Running Automated Salesperson Adversary Bot ({args.runs} seed sweeps, 0 voice credits) ===")
    for sweep in range(args.runs):
        seed = 100 + sweep * 17
        results = await run_all_adversary_scenarios(seed=seed)
        for r in results:
            total += 1
            status = "PASS" if r.passed else "FAIL"
            if not r.passed:
                failed += 1
            print(f"[Sweep {sweep + 1} | {status}] {r.scenario_name} ({r.turns_executed} turns) -> {r.details}")

    print(f"\nSummary: {total - failed}/{total} passed.")
    if failed > 0:
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
