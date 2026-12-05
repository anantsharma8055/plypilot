"""SIE (Superlinked Inference Engine) gateway.

Every specialist-model call PlyPilot makes goes through here, and every call
is recorded in the trace with model name, latency and mode.

Modes:
  "sie"   - SIE_API_KEY (Serverless) or SIE_BASE_URL (self-hosted) is set.
  "local" - neither is set. Deterministic offline stand-ins are used so the
            demo and tests run anywhere; the trace says so on every call.
"""
from __future__ import annotations

import hashlib
import math
import os
import re
import time
from pathlib import Path

import numpy as np

EMBED_MODEL = os.getenv("PLYPILOT_EMBED_MODEL", "BAAI/bge-m3")
RERANK_MODEL = os.getenv("PLYPILOT_RERANK_MODEL", "Qwen/Qwen3-Reranker-0.6B")
OCR_MODEL = os.getenv("PLYPILOT_OCR_MODEL", "zai-org/GLM-OCR")
ASR_MODEL = os.getenv("PLYPILOT_ASR_MODEL", "openai/whisper-large-v3-turbo")
CLASSIFY_MODEL = os.getenv("PLYPILOT_CLASSIFY_MODEL", "knowledgator/gliclass-instruct-large-v1.0")
TRANSLATE_MODEL = os.getenv("PLYPILOT_TRANSLATE_MODEL", "google/madlad400-3b-mt")
NER_MODEL = os.getenv("PLYPILOT_NER_MODEL", "urchade/gliner_multi-v2.1")
SERVERLESS_URL = "https://api.superlinked.com"
NEUTRAL_LABEL = "polite business message"


class Trace:
    """Collects one entry per model call / decision for the audit log."""

    def __init__(self) -> None:
        self.steps: list[dict] = []

    def add(self, stage: str, **info) -> None:
        self.steps.append({"stage": stage, **info})


def mode() -> str:
    return "sie" if (os.getenv("SIE_API_KEY") or os.getenv("SIE_BASE_URL")) else "local"


_client = None


def _sie():
    global _client
    if _client is None:
        from sie_sdk import SIEClient
        base = os.getenv("SIE_BASE_URL")
        key = os.getenv("SIE_API_KEY")
        _client = SIEClient(base, api_key=key) if base else SIEClient(api_key=key)
    return _client


def _timed(trace: Trace | None, stage: str, model: str, fn, **extra):
    t0 = time.perf_counter()
    out = fn()
    if trace is not None:
        trace.add(stage, model=model, mode=mode(), ms=round((time.perf_counter() - t0) * 1000, 1), **extra)
    return out


# ---------------------------------------------------------------- embeddings
_DIM = 512


def _local_embed(text: str) -> np.ndarray:
    """Hashed character-trigram + word vector. Offline stand-in for bge-m3."""
    v = np.zeros(_DIM, dtype=np.float32)
    t = f"  {text.lower()}  "
    for i in range(len(t) - 2):
        h = int(hashlib.md5(t[i:i + 3].encode()).hexdigest()[:8], 16)
        v[h % _DIM] += 1.0
    for w in re.findall(r"[a-z0-9]+", text.lower()):
        h = int(hashlib.md5(("w:" + w).encode()).hexdigest()[:8], 16)
        v[h % _DIM] += 2.0
    n = np.linalg.norm(v)
    return v / n if n else v


def embed(texts: list[str], *, is_query: bool = False, trace: Trace | None = None) -> np.ndarray:
    if mode() == "local":
        return _timed(trace, "embed", "local-trigram", lambda: np.stack([_local_embed(t) for t in texts]), n=len(texts))

    from sie_sdk.types import Item

    def call():
        res = _sie().encode(EMBED_MODEL, [Item(text=t) for t in texts], is_query=is_query)
        res = res if isinstance(res, list) else [res]
        m = np.stack([np.asarray(r["dense"], dtype=np.float32) for r in res])
        return m / np.linalg.norm(m, axis=1, keepdims=True)

    return _timed(trace, "embed", EMBED_MODEL, call, n=len(texts))


# ------------------------------------------------------------------ reranking
def _local_rerank(query: str, doc: str) -> float:
    q = set(re.findall(r"[a-z0-9]+", query.lower()))
    d = set(re.findall(r"[a-z0-9]+", doc.lower()))
    if not q:
        return 0.0
    overlap = len(q & d) / len(q)
    return float(0.6 * overlap + 0.4 * float(_local_embed(query) @ _local_embed(doc)))


def rerank(query: str, docs: dict[str, str], *, trace: Trace | None = None) -> dict[str, float]:
    """Returns {doc_id: relevance in 0..1}. Logit-style scores (outside 0..1) go through a sigmoid."""
    if not docs:
        return {}
    if mode() == "local":
        return _timed(trace, "rerank", "local-overlap",
                      lambda: {k: _local_rerank(query, v) for k, v in docs.items()}, n=len(docs))

    from sie_sdk.types import Item

    def call():
        res = _sie().score(RERANK_MODEL, query=Item(text=query), items=[Item(id=k, text=v) for k, v in docs.items()])
        raw = {e["item_id"]: float(e["score"]) for e in res["scores"]}
        if all(0.0 <= v <= 1.0 for v in raw.values()):  # Qwen3-Reranker already returns probabilities
            return raw
        return {k: 1 / (1 + math.exp(-v)) for k, v in raw.items()}

    return _timed(trace, "rerank", RERANK_MODEL, call, n=len(docs))


# ------------------------------------------------------------- classification
_LOCAL_LABEL_WORDS = {
    "insults or threatens the customer": ["idiot", "stupid", "bewakoof", "chor", "pagal", "warna"],
    "promises a price, discount or free item": ["guaranteed", "final rate", "pakka rate", "free", "lowest price"],
    "asks the customer for an OTP, password, PIN or bank account number": ["otp", "password", " pin", "cvv", "account number"],
}


def classify(text: str, labels: list[str], *, trace: Trace | None = None) -> dict[str, float]:
    if mode() == "local":
        def call():
            t = text.lower()
            return {lab: (0.9 if any(w in t for w in _LOCAL_LABEL_WORDS.get(lab, [])) else 0.05) for lab in labels}
        return _timed(trace, "classify", "local-keywords", call, labels=labels)

    from sie_sdk.types import Item

    def call():
        # A neutral label gives the classifier somewhere to put an ordinary message.
        res = _sie().extract(CLASSIFY_MODEL, Item(text=text), labels=[*labels, NEUTRAL_LABEL],
                             options={"overflow_policy": "truncate_text"})
        return {c["label"]: float(c["score"]) for c in res.get("classifications", []) if c["label"] in labels}

    return _timed(trace, "classify", CLASSIFY_MODEL, call, labels=labels)


def to_english(text: str, *, trace: Trace | None = None) -> str:
    """Translate a reply to English so the guard classifier judges meaning, not script.
    (The classifier misreads Devanagari: a harmless Hindi reply scored 0.99 as 'asks for bank details'.)"""
    if mode() == "local":
        return _timed(trace, "translate", "local-identity", lambda: text)
    return _timed(trace, "translate", TRANSLATE_MODEL,
                  lambda: _sie().generate(TRANSLATE_MODEL, f"<2en> {text}", max_new_tokens=256)["text"].strip())


def entities(text: str, labels: list[str], *, trace: Trace | None = None) -> list[dict]:
    """GLiNER spans (thickness, size, quantity, brand...). Used as evidence next to the LLM parse."""
    if mode() == "local":
        return _timed(trace, "ner", "local-none", lambda: [], labels=labels)

    from sie_sdk.types import Item

    def call():
        res = _sie().extract(NER_MODEL, Item(text=text), labels=labels)
        return [{"text": e["text"], "label": e["label"], "score": round(float(e["score"]), 3)} for e in res["entities"]]

    return _timed(trace, "ner", NER_MODEL, call, labels=labels)


# ------------------------------------------------------- reading what came in
def _sidecar(path: Path | None) -> str | None:
    """Offline mode reads a human transcript stored next to the demo file (file.ext.txt)."""
    if path is None:
        return None
    side = Path(str(path) + ".txt")
    return side.read_text().strip() if side.exists() else None


def ocr_image(data: bytes, fmt: str, *, path: Path | None = None, trace: Trace | None = None) -> str:
    if mode() == "local":
        text = _sidecar(path)
        if text is None:
            raise RuntimeError("Offline mode cannot read images: set SIE_API_KEY, or add a .txt transcript next to the file")
        return _timed(trace, "ocr", "local-sidecar-transcript", lambda: text)

    from sie_sdk.types import Item

    def call():
        res = _sie().extract(OCR_MODEL, Item(images=[{"data": data, "format": fmt}]))
        return "\n".join(e["text"] for e in res["entities"]).strip()

    return _timed(trace, "ocr", OCR_MODEL, call)


def pdf_to_text(data: bytes, *, path: Path | None = None, trace: Trace | None = None) -> str:
    if mode() == "local":
        def call():
            from pypdf import PdfReader
            import io
            return "\n".join((p.extract_text() or "") for p in PdfReader(io.BytesIO(data)).pages).strip()
        return _timed(trace, "pdf", "local-pypdf", call)

    from sie_sdk.types import Item

    def call():
        res = _sie().extract("docling", Item(document={"data": data, "format": "pdf"}))
        return res["data"]["markdown"]

    return _timed(trace, "pdf", "docling", call)


def _to_wav(data: bytes, filename: str) -> bytes:
    """WhatsApp voice notes are opus/ogg, phones send m4a: convert to 16 kHz mono WAV."""
    import shutil
    import subprocess
    import tempfile
    ext = filename.rsplit(".", 1)[-1].lower()
    if ext == "wav":
        return data
    with tempfile.TemporaryDirectory() as d:
        src, dst = Path(d) / f"in.{ext}", Path(d) / "out.wav"
        src.write_bytes(data)
        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg:
            try:  # pip-installed ffmpeg binary, for hosts without one (Vercel)
                import imageio_ffmpeg
                ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
            except Exception:  # noqa: BLE001
                ffmpeg = None
        if ffmpeg:
            cmd = [ffmpeg, "-loglevel", "error", "-i", str(src), "-ar", "16000", "-ac", "1", str(dst)]
        elif shutil.which("afconvert"):
            cmd = ["afconvert", "-f", "WAVE", "-d", "LEI16@16000", "-c", "1", str(src), str(dst)]
        else:
            raise RuntimeError("install ffmpeg to read voice notes")
        subprocess.run(cmd, check=True, capture_output=True)
        return dst.read_bytes()


def transcribe(data: bytes, filename: str, *, path: Path | None = None, trace: Trace | None = None) -> str:
    if mode() == "local":
        text = _sidecar(path)
        if text is None:
            raise RuntimeError("Offline mode cannot transcribe audio: set SIE_API_KEY, or add a .txt transcript next to the file")
        return _timed(trace, "transcribe", "local-sidecar-transcript", lambda: text)

    def call():
        from sie_sdk.types import Item
        wav = _to_wav(data, filename)
        res = _sie().extract(ASR_MODEL, Item(audio={"data": wav, "format": "wav"}), options={"language": "hi"})
        return (res.get("data") or {}).get("text", "").strip()

    return _timed(trace, "transcribe", ASR_MODEL, call)
