# PitchCraft 3 · conversation build plan

Lab only. Start from 7398daa on development/v3. Keep the demo, its credentials, data, routes and processes unchanged. No model swap or new paid traffic.

## What we observed

The prior review found 39 of 44 warm replies over 30 words. That sample mixed languages and test conditions. The Antigravity investigation measured a text request at 676 ms. Neither result is an end-to-end voice benchmark. Its native transport and temporary credentials are useful. The two major regressions to address first are treating a final transcript fragment as the whole turn and writing the price decision both during a tool check and during transcript sync.

## Build sequence

1. **Keep every word in the right turn.** Attribute deltas by transcript ID and the original speaker. Separate committed text from replaceable hypotheses. Handle overlaps, repeated stops, mute, hangup and a dropped acknowledgement. Persist the same event once. Exercise via deterministic, offline SDK event fixtures.
2. **Keep a coherent buyer.** Preview a price decision without writing it. Commit on final speech only. Never score a cut-off buyer fragment as a completed agreement. Preserve actual questions, answered issues and unfulfilled promises through replay. Distinguish warm enquiries, cold calls and callbacks in both audio routes.
3. **Make the buyer listen.** Vary response length by intent. When a concern is settled, acknowledge it and give the floor back. Avoid interviewing the caller. Recognize Hindi and Hinglish repairs, requests for time, short listening cues and mid-sentence pauses. Keep the existing pricing, consent and disclosure constraints authoritative.
4. **Make call state obvious.** Surface actual connection, mute, speech, interruptions and sync errors without hiding the selected mode. Replace price and speed promises with the observed route. Show limits on English-optimized speech. Keep the primary action accessible with keyboard and touch.
5. **Ship an isolated release.** Test unit, API, browser event and build paths. Compare branch and server versions, stage away from live files, switch only lab services and verify guest rejection, authenticated API, and zero synthetic calls left. Roll back the lab independently if readiness fails.

## Validation before any promotion

Use the same seeded pairings on the previous and candidate build. Run 12 scripts × English, Hindi and Hinglish × warm and cold × two repetitions per route. Include a number correction, interruptions, a promised brochure, delayed approval, unanswered question, request to end, duplicate delivery, silence, price versus year, a missing document, an explicit callback and return after a disconnect. Use fictional voices with permission. Count missing, duplicate and misattributed turns, incorrect deal decisions and repeated questions. Release blockers include a private fact revealed, a false commitment or a missing finalized trainee turn.

For a separately authorized listening study, randomize versions and ask bilingual raters which sounds more like a real buyer, which listened better and why. Include ties and report confidence intervals by scenario. Target at least 65% preference, with no drop in factual consistency. Measure microphone speech-end to first rendered sample and interruption to audible silence on desktop and mobile. Aim for median below one second and p95 below 1.8 seconds, interruption p95 below 200 ms. Do not promote on text timings or a small sample alone.

## Limits

Native WebRTC plays remote audio directly. Its tool and instructions guide the model. Server-side transcript checks cannot retract audio already heard. Use the cascaded path when pre-playback enforcement is required. Transcripts alone cannot measure the listener's confidence, emotional state or exact playback position. Keep the V3 speech-assessment experiment separate from buyer behavior.
