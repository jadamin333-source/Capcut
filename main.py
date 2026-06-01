"""CapCut Agent — FastAPI backend with SSE progress streaming."""
import asyncio, json, os, tempfile, time
from pathlib import Path

from fastapi import FastAPI, File, UploadFile, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sse_starlette.sse import EventSourceResponse

from silence      import detect_silence, get_duration, silence_to_keep
from asr          import transcribe
from filler       import find_fillers, apply_cuts
from draft_builder import make_draft

app = FastAPI(title="CapCut Agent")

UPLOAD_DIR = Path("uploads")
UPLOAD_DIR.mkdir(exist_ok=True)

# Draft output directory — user can override via env CAPCUT_DRAFT_ROOT
DRAFT_ROOT = Path(os.environ.get("CAPCUT_DRAFT_ROOT", "drafts"))
DRAFT_ROOT.mkdir(exist_ok=True)


# ── SSE pipeline ──────────────────────────────────────────────────────────────

async def _pipeline(video_path: str, options: dict):
    """Async generator yielding SSE events."""

    async def step(name: str, msg: str):
        yield {"event": "step", "data": json.dumps({"step": name, "msg": msg})}
        await asyncio.sleep(0.5)   # min visible delay

    # 1. Silence detection
    async for e in step("silence", "무음 구간 감지 중…"):
        yield e
    silences = await asyncio.to_thread(
        detect_silence, video_path,
        options.get("noise_db", -35),
        options.get("min_silence_s", 0.4),
    )
    total_dur = await asyncio.to_thread(get_duration, video_path)
    keep_segs = silence_to_keep(silences, total_dur)
    yield {"event": "progress", "data": json.dumps({
        "step": "silence",
        "silence_count": len(silences),
        "keep_count": len(keep_segs),
        "original_dur_s": round(total_dur, 2),
    })}

    # 2. ASR
    async for e in step("asr", "음성 인식(Whisper) 처리 중…"):
        yield e
    transcript = await transcribe(video_path)
    yield {"event": "progress", "data": json.dumps({
        "step": "asr",
        "segment_count": len(transcript["segments"]),
        "word_count":    len(transcript["words"]),
        "preview":       transcript["full_text"][:120],
    })}

    # 3. Filler / NG detection
    async for e in step("filler", "잔말·NG 구간 분석 중…"):
        yield e
    cuts     = find_fillers(transcript["segments"], transcript["words"])
    refined  = apply_cuts(keep_segs, cuts)
    await asyncio.sleep(0.5)
    yield {"event": "progress", "data": json.dumps({
        "step": "filler",
        "cut_count":    len(cuts),
        "final_segs":   len(refined),
    })}

    # 4. Build draft + subtitles
    async for e in step("draft", "캡컷 드래프트 생성 중…"):
        yield e
    stem      = Path(video_path).stem
    draft_dir = await asyncio.to_thread(
        make_draft,
        video_path,
        refined,
        transcript["segments"],   # segment-level subtitles
        DRAFT_ROOT,
        stem + "_agent",
    )
    saved_dur_s = sum(s["end"] - s["start"] for s in refined)
    cut_dur_s   = total_dur - saved_dur_s
    yield {"event": "done", "data": json.dumps({
        "draft_path":    str(draft_dir),
        "original_dur_s": round(total_dur, 2),
        "saved_dur_s":   round(saved_dur_s, 2),
        "cut_dur_s":     round(cut_dur_s, 2),
        "seg_count":     len(refined),
        "subtitle_count": len(transcript["segments"]),
        "transcript":    transcript["full_text"],
    })}


@app.post("/process")
async def process(file: UploadFile = File(...),
                  noise_db: float = -35,
                  min_silence_s: float = 0.4):
    suffix = Path(file.filename).suffix.lower()
    if suffix not in {".mp4", ".mov", ".avi", ".mkv", ".webm"}:
        raise HTTPException(400, "지원하지 않는 파일 형식입니다.")

    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=suffix, dir=UPLOAD_DIR)
    content = await file.read()
    tmp.write(content)
    tmp.flush()
    tmp.close()

    opts = {"noise_db": noise_db, "min_silence_s": min_silence_s}

    return EventSourceResponse(
        _pipeline(tmp.name, opts),
        media_type="text/event-stream",
    )


@app.get("/", response_class=HTMLResponse)
async def index():
    return (Path(__file__).parent / "static" / "index.html").read_text()


app.mount("/static", StaticFiles(directory="static"), name="static")
