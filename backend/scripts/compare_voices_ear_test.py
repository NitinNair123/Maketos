"""Week-1 Ear-Test Script: Audition Sarvam Bulbul vs ElevenLabs Flash v2.5 on 10 Real Hinglish Lines.

Usage:
    python scripts/compare_voices_ear_test.py --limit 3
"""

import argparse
import asyncio
import base64
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import settings
from app.voice.elevenlabs_provider import ElevenLabsTTSProvider
from app.voice.sarvam_provider import SarvamVoiceProvider

HINGLISH_OBJECTION_LINES = [
    "Dekhiye bhaiya, PhysicsWallah ₹4,500 mein full batch de raha hai, aap ₹25,000 kyun maang rahe ho?",
    "Online batch mein shuru mein sab mentor support bolte hain, baad mein koi phone nahi uthata.",
    "Abhi payment link mat bhejiye, pehle mujhe apne father se discuss karna padega.",
    "Honestly, my budget is around ₹15,000 max. Usse upar stretch karna mushkil hai.",
    "Can you share written proof of your refund policy? Verbal promises pe bharosa nahi hota.",
    "Look, I'm between two meetings right now—30 seconds mein bataiye main difference kya hai?",
    "25% discount aap bina pooche de rahe ho? Phir toh actual price pehle se inflated hoga.",
    "WhatsApp pe brochure bhej dijiye, weekend pe aaram se dekh ke batata hoon.",
    "Mera cousin pichhle saal online coaching liya tha, 3 hafte baad backlog ban gaya.",
    "Theek hai, 14-day refund window hai toh EMI process bataiye kaise kaam karta hai.",
]


async def main() -> None:
    parser = argparse.ArgumentParser(description="Audition Sarvam vs ElevenLabs on Hinglish lines")
    parser.add_argument("--limit", type=int, default=3, help="Number of lines to synthesize (default 3 to save credits)")
    args = parser.parse_args()

    out_dir = Path(__file__).resolve().parents[1] / "ear_test_outputs"
    out_dir.mkdir(exist_ok=True)
    lines = HINGLISH_OBJECTION_LINES[: max(1, min(10, args.limit))]

    sarvam = SarvamVoiceProvider()
    eleven = ElevenLabsTTSProvider()

    print(f"=== Running Hinglish Voice Ear Test ({len(lines)} lines) ===")
    print(f"Sarvam Key Configured:     {'YES' if settings.sarvam_api_key.strip() else 'NO'}")
    print(f"ElevenLabs Key Configured: {'YES' if settings.elevenlabs_api_key.strip() else 'NO'}")

    for idx, line in enumerate(lines, start=1):
        print(f"\n[Line {idx}] {line}")
        if settings.sarvam_api_key.strip():
            try:
                res_s = await sarvam.synthesize(line, voice_id="abhilash", language_code="hi-IN", emotion="guarded")
                if res_s.audio_base64:
                    fpath = out_dir / f"line_{idx:02d}_sarvam_abhilash.wav"
                    fpath.write_bytes(base64.b64decode(res_s.audio_base64))
                    print(f"  -> Sarvam Bulbul:     {res_s.latency_ms}ms | {res_s.characters_billed} chars -> {fpath.name}")
            except Exception as exc:
                print(f"  -> Sarvam Error:      {exc}")

        if settings.elevenlabs_api_key.strip():
            try:
                res_e = await eleven.synthesize(
                    line, voice_id="pNInz6obpgDQGcFmaJgB", language_code="en-IN", emotion="guarded"
                )
                if res_e.audio_base64:
                    fpath = out_dir / f"line_{idx:02d}_elevenlabs_flash.mp3"
                    fpath.write_bytes(base64.b64decode(res_e.audio_base64))
                    print(f"  -> ElevenLabs Flash:  {res_e.latency_ms}ms | {res_e.characters_billed} chars -> {fpath.name}")
            except Exception as exc:
                print(f"  -> ElevenLabs Error:  {exc}")

    if not settings.sarvam_api_key.strip() and not settings.elevenlabs_api_key.strip():
        print("\nNote: Add SARVAM_API_KEY and/or ELEVENLABS_API_KEY in .env to generate audio files in ear_test_outputs/.")


if __name__ == "__main__":
    asyncio.run(main())
