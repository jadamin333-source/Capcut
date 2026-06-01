"""ASR via faster-whisper with content-hash caching and asyncio Lock."""
import asyncio, hashlib, json
from pathlib import Path
from faster_whisper import WhisperModel

_lock = asyncio.Lock()
_model: WhisperModel | None = None
CACHE_DIR = Path(".asr_cache")


def _get_model() -> WhisperModel:
    global _model
    if _model is None:
        _model = WhisperModel("base", device="cpu", compute_type="int8")
    return _model


def _content_hash(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


async def transcribe(video_path: str) -> dict:
    """Return {segments: [{start,end,text},...], words: [{start,end,word},...], full_text: str}"""
    CACHE_DIR.mkdir(exist_ok=True)
    key   = _content_hash(video_path)
    cache = CACHE_DIR / f"{key}.json"

    if cache.exists():
        return json.loads(cache.read_text())

    async with _lock:
        # double-check inside lock
        if cache.exists():
            return json.loads(cache.read_text())

        model = _get_model()
        segments_iter, _ = await asyncio.to_thread(
            model.transcribe,
            video_path,
            language="ko",
            word_timestamps=True,
            beam_size=5,
        )
        segments = []
        words    = []
        texts    = []
        for seg in segments_iter:
            segments.append({"start": seg.start, "end": seg.end, "text": seg.text.strip()})
            texts.append(seg.text.strip())
            if seg.words:
                for w in seg.words:
                    words.append({"start": w.start, "end": w.end, "word": w.word.strip()})

        result = {
            "segments": segments,
            "words":    words,
            "full_text": " ".join(texts),
        }
        cache.write_text(json.dumps(result, ensure_ascii=False, indent=2))
        return result
