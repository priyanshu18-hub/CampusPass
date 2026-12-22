"""Download and cache all ML models locally so runtime never needs internet."""

from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
MODELS_DIR = BASE_DIR / "models"


def main() -> None:
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    os.environ["HF_HOME"] = str(MODELS_DIR / "hf_cache")
    os.environ.setdefault("TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD", "1")

    print("1. Checking dlib-bin...")
    import dlib  # noqa: F401

    print(f"   dlib version: {dlib.__version__}")

    print("2. Checking Resemblyzer and caching VoiceEncoder...")
    from resemblyzer import VoiceEncoder

    encoder = VoiceEncoder()
    print(f"   VoiceEncoder loaded on {encoder.device}")

    print("3. Downloading Faster-Whisper base.en (optional spoken-digit model)...")
    from faster_whisper import WhisperModel

    whisper_dir = MODELS_DIR / "whisper"
    whisper_dir.mkdir(parents=True, exist_ok=True)
    _ = WhisperModel("base.en", device="cpu", compute_type="int8", download_root=str(whisper_dir))
    print(f"   Faster-Whisper base.en cached in {whisper_dir}")

    print("All models cached successfully.")


if __name__ == "__main__":
    main()
