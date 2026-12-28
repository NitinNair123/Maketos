"""One CPU session per worker. Audio context and recurrent state are per mic turn."""
import hashlib
from functools import lru_cache
from pathlib import Path

import numpy as np

MODEL = Path(__file__).resolve().parents[2] / "models" / "silero-v6.3.onnx"
SHA256 = "f6f4407b41e05e277e7f5cfd9b9ae957b1dfe763c6076a934734c0b448e09b31"


@lru_cache(maxsize=1)
def session():
    import onnxruntime as rt
    data = MODEL.read_bytes()
    if hashlib.sha256(data).hexdigest() != SHA256:
        raise ValueError("Silero model checksum mismatch")
    options = rt.SessionOptions()
    options.intra_op_num_threads = options.inter_op_num_threads = 1
    return rt.InferenceSession(data, sess_options=options, providers=["CPUExecutionProvider"])


def speech_mask(pcm: bytes, joins: list[int]) -> np.ndarray:
    runtime = session()
    samples = np.frombuffer(pcm, "<i2")
    mask = np.zeros(len(samples), dtype=bool)
    sr = np.array(16000, dtype=np.int64)
    start = 0
    for end in [*joins, len(samples)]:
        state = np.zeros((2, 1, 128), np.float32)
        x = np.pad(samples[start:end].astype(np.float32) / 32768, (64, (start-end) % 512))
        for pos in range(0, end-start, 512):
            prob, state = runtime.run(None, {"input": x[None, pos:pos+576], "state": state, "sr": sr})
            mask[start+pos:min(end, start+pos+512)] = prob.item() >= .5
        start = end
    return mask
