"""Run from backend with python -m scripts.install_silero before enabling voice reviews."""
import hashlib
from urllib.request import urlopen
from app.engines.silero import MODEL, SHA256

if __name__ == "__main__":
    url = "https://raw.githubusercontent.com/snakers4/silero-vad/v6.3/src/silero_vad/data/silero_vad.onnx"
    with urlopen(url, timeout=60) as response:
        data = response.read(4 * 1024 * 1024)
    if hashlib.sha256(data).hexdigest() != SHA256:
        raise SystemExit("Unexpected Silero model checksum")
    MODEL.parent.mkdir(exist_ok=True)
    temp = MODEL.with_suffix(".tmp")
    temp.write_bytes(data)
    temp.replace(MODEL)
