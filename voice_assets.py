"""Paths and verified downloads for LIA's offline audio models."""

import hashlib
import os
import shutil
import tempfile
import urllib.request
from pathlib import Path


VOICE_NAME = "en_US-hfc_female-medium.onnx"
VOICE_SOURCE = (
    "https://huggingface.co/rhasspy/piper-voices/resolve/"
    "7f7248cb2292547173368a01e70853b8cb31e605/en/en_US/hfc_female/medium/"
)
FEATURE_SOURCE = "https://github.com/dscripka/openWakeWord/releases/download/v0.5.1/"


def voice_path():
    data = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    return data / "lia" / "voices" / VOICE_NAME


def _digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _download(url, path, checksum=None):
    if path.is_file() and (not checksum or _digest(path) == checksum):
        return
    print(f"Downloading {path.name}…", flush=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
    try:
        with urllib.request.urlopen(url, timeout=45) as source, temporary.open("wb") as output:
            shutil.copyfileobj(source, output)
        if checksum and _digest(temporary) != checksum:
            raise ValueError(f"Checksum mismatch for {path.name}")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def install_models():
    import openwakeword

    voice = voice_path()
    assets = [
        (VOICE_SOURCE + VOICE_NAME, voice,
         "914c473788fc1fa8b63ace1cdcdb44588f4ae523d3ab37df1536616835a140b7"),
        (VOICE_SOURCE + VOICE_NAME + ".json", voice.with_suffix(".onnx.json"),
         "03f1fa0622b80463283592d97aca9f6e89aec345a5c56b7257723e0093c58b6c"),
        (VOICE_SOURCE + "MODEL_CARD", voice.parent / "hfc_female.MODEL_CARD", None),
    ]
    models = Path(openwakeword.__file__).parent / "resources" / "models"
    feature_models = {
        "embedding_model.onnx": "70d164290c1d095d1d4ee149bc5e00543250a7316b59f31d056cff7bd3075c1f",
        "melspectrogram.onnx": "ba2b0e0f8b7b875369a2c89cb13360ff53bac436f2895cced9f479fa65eb176f",
    }
    assets.extend((FEATURE_SOURCE + name, models / name, checksum)
                  for name, checksum in feature_models.items())
    for url, path, checksum in assets:
        _download(url, path, checksum)

    # Load both models to catch missing dependencies before first launch.
    import numpy as np
    from openwakeword.model import Model
    from piper import PiperVoice

    wakeword = Path(__file__).parent / "wakeword" / "hey_lia.onnx"
    detector = Model(wakeword_models=[str(wakeword)], inference_framework="onnx")
    detector.predict(np.zeros(1280, dtype=np.int16))
    if not any(chunk.audio_int16_bytes for chunk in PiperVoice.load(voice).synthesize("Lia is ready.")):
        raise RuntimeError("Piper did not generate audio")


if __name__ == "__main__":
    install_models()
