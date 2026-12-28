"""Offline by default. Only the nine known synthetic clips are eligible for upload."""
import argparse
import asyncio
import base64
import hashlib
import json
import math
import os
import sys
import time
from pathlib import Path
from statistics import mean

import httpx
from dotenv import dotenv_values

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.config import ROOT_ENV, LOCAL_ENV, settings
from app.engines.acoustics import acoustic_profile
from app.engines.delivery import Assessment, DeliverySample, delivery_prompt, review_delivery, validated_sample

MANIFEST = Path(__file__).with_name("delivery_clips.json")
GPT = "gpt-audio-1.5"


def load_clips(directory):
    clips = {}
    for name, digest in json.loads(MANIFEST.read_text()).items():
        data = (directory / name).read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f"Unexpected audio in {name}. No uploads made.")
        encoded, _ = validated_sample(base64.b64encode(data).decode())
        clips[name] = encoded
    return clips


def provider_key(provider, enabled):
    if provider == "offline":
        return ""
    if not enabled:
        raise ValueError("Network disabled. Select a provider and explicitly allow upload.")
    if provider == "gemini":
        key = settings.gemini_api_key
    else:
        name = {"gpt":"OPENAI_API_KEY", "hume":"HUME_API_KEY"}[provider]
        env = {**dotenv_values(ROOT_ENV), **dotenv_values(LOCAL_ENV), **os.environ}
        if provider == "hume" and env.get("PITCHCRAFT_HUME_BENCHMARK") != "enabled":
            raise ValueError("Hume disabled")
        key = env.get(name)
    if not key or not key.strip():
        raise ValueError(f"Missing {provider} credentials")
    return key.strip()


async def gpt(client, key, audio, profile):
    prompt = delivery_prompt(profile) + (
        '\nReturn only one JSON object with fields assessable (boolean), confidence and '
        'modulation (integers), evidence (3-350 characters), exercise (3-280 characters).'
    )
    response = await client.post("https://api.openai.com/v1/chat/completions",
        headers={"Authorization": f"Bearer {key}"},
        json={"model": GPT, "modalities": ["text"], "store": False,
              "temperature": 0.1, "max_completion_tokens": 350,
              "messages": [{"role":"user", "content":[
                  {"type":"text", "text":prompt},
                  {"type":"input_audio", "input_audio":{"format":"wav", "data":audio}},
              ]}]})
    response.raise_for_status()
    data = response.json()
    content = data["choices"][0]["message"]["content"].strip()
    rating = Assessment.model_validate_json(content.removeprefix("```json").removesuffix("```").strip())
    if not rating.assessable:
        return {"status":"insufficient"}
    return {"status":"rated", "model":data.get("model", GPT), "confidence":rating.confidence,
            "modulation":rating.modulation, "usage":data.get("usage")}


def hume_metrics(data):
    # Each measurement can overlap its predecessor. Weight only new time.
    totals, durations, last = {}, {}, {}
    for m in sorted(data["measurements"], key=lambda x:x["audio_end_ms"]):
        uid, end = m["utterance_id"], m["audio_end_ms"]
        weight = end - max(m["audio_start_ms"], last.get(uid, 0))
        if weight <= 0:
            continue
        last[uid] = end
        for attr in m["voice_attributes"]:
            name, p = attr["name"], float(attr["probability"])
            if not math.isfinite(p) or not 0 <= p <= 1:
                raise ValueError("Invalid probability")
            totals[name] = totals.get(name, 0) + p * weight
            durations[name] = durations.get(name, 0) + weight
    return {"status":"measured" if totals else "insufficient",
            "attributes":{name:round(v / durations[name], 5) for name,v in totals.items()}}


async def hume(client, key, audio):
    response = await client.post("https://api.cloud.hume.ai/v1/expression/audio/file",
        headers={"X-Hume-Api-Key":key},
        files={"file":("speech.wav", base64.b64decode(audio), "audio/wav"),
               "config":(None, '{"measurement_timer_ms":10000}', "application/json")})
    response.raise_for_status()
    return hume_metrics(response.json())


def summary(rows):
    result = {}
    for metric, start, finish in [("confidence",0,1), ("modulation",1,2), ("monotone",1,2)]:
        changes = []
        for script in (0,4,8):
            a,b = (rows.get(f"t{script}v{v}.wav",{}) for v in (start,finish))
            if metric == "monotone":
                a,b = a.get("attributes",{}), b.get("attributes",{})
            if metric in a and metric in b:
                changes.append(b[metric]-a[metric])
        if changes:
            direction = -1 if metric == "monotone" else 1
            result[metric] = {"pairs":len(changes), "expected_direction":sum(x*direction>0 for x in changes),
                              "ties":changes.count(0), "mean_change":round(mean(changes),4)}
    return result


async def run(directory, provider="offline", enabled=False):
    key = provider_key(provider, enabled)
    clips = load_clips(directory)
    rows = {}
    async with httpx.AsyncClient(timeout=60, follow_redirects=False) as client:
        for name,audio in clips.items():
            profile = acoustic_profile(base64.b64decode(audio)[44:])
            started = time.monotonic()
            try:
                if provider == "offline":
                    row = {"status":"measured","sections":profile}
                elif provider == "gemini":
                    d = await review_delivery(DeliverySample(consent=True, wav=audio))
                    row = {k:d[k] for k in ("model","status","confidence","modulation") if k in d}
                elif provider == "gpt":
                    row = await gpt(client, key, audio, profile)
                elif provider == "hume":
                    row = await hume(client, key, audio)
                else:
                    raise ValueError("Unknown provider")
            except httpx.HTTPStatusError as exc:
                rows[name] = {"status":"http_error","code":exc.response.status_code}
                break
            except (httpx.RequestError, KeyError, ValueError, TypeError, IndexError, AttributeError):
                row = {"status":"unavailable"}
            rows[name] = {**row, "elapsed_s":round(time.monotonic()-started,2)}
    return {"provider":provider, "clips":rows, "summary":summary(rows)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--provider", choices=["offline","gemini","gpt","hume"], default="offline")
    parser.add_argument("--allow-upload", action="store_true")
    args = parser.parse_args()
    try:
        result = asyncio.run(run(args.directory, args.provider, args.allow_upload))
    except (ValueError, OSError) as error:
        parser.error(str(error))
    print(json.dumps(result,indent=2))
    if len(result["clips"]) != 9 or any(x["status"] not in {"measured","rated"} for x in result["clips"].values()):
        sys.exit(1)
