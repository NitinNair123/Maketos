# Voice delivery benchmark

Run from backend with the project's locked Python environment. The private fixture
directory contains the same nine synthetic WAV files used in the listening report.
The manifest verifies all files before any uploads. Keep recordings and results
out of git. The script has no call or dashboard route.

```sh
python scripts/benchmark_delivery.py /path/to/clips
python scripts/benchmark_delivery.py /path/to/clips --provider gemini --allow-upload
python scripts/benchmark_delivery.py /path/to/clips --provider gpt --allow-upload
```

The first command runs locally without credentials. Each network command sends
the nine synthetic clips to the selected service and may incur charges. GPT uses
OPENAI_API_KEY and gpt-audio-1.5 with text output only. Keep credentials in the
server environment or the private project .env file. Never paste keys into chat,
command arguments or version control. The CLI emits JSON without raw audio.
Stop on HTTP errors and check coverage before interpreting results.

Hume Expression Measurement is disabled by default. It requires separate API
access, HUME_API_KEY, PITCHCRAFT_HUME_BENCHMARK=enabled, the hume provider and
explicit upload approval. Leave it off until a paid test is authorized. Its
[upload endpoint](https://dev.hume.ai/expression-measurement/docs/audio/upload)
accepts mono 16 kHz PCM WAV. The adapter aggregates voice attributes by new
elapsed time per measurement, ignoring duplicate overlap. Monotone probability
is expected to drop on expressive versions. It is not a confidence rating.
No provider switch or upload of trainee audio is part of this benchmark.

## Reading the results

Scripts 0, 4 and 8 cover opening, objection handling and closing. Variants 0, 1
and 2 represent hesitant/flat, steady/flat and steady/expressive speech.
Confidence compares 1 against 0. Modulation compares 2 against 1. Ties and
missing pairs are reported separately. GPT and Gemini receive the same audio,
coaching instructions and measured acoustic profile. Hume evaluates audio alone.
Scores describe delivery, not a speaker's internal state. A single synthetic
English speaker cannot establish real-world accuracy.
