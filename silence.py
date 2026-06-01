"""Silence detection via ffmpeg silencedetect filter."""
import subprocess, re, json
from pathlib import Path


def detect_silence(video_path: str, noise_db: float = -35, min_silence_s: float = 0.4) -> list[dict]:
    """Return list of {start, end} silence intervals in seconds."""
    cmd = [
        "ffmpeg", "-i", video_path,
        "-af", f"silencedetect=noise={noise_db}dB:d={min_silence_s}",
        "-f", "null", "-"
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    output = result.stderr

    starts = [float(m) for m in re.findall(r"silence_start: ([\d.]+)", output)]
    ends   = [float(m) for m in re.findall(r"silence_end: ([\d.]+)", output)]

    silences = []
    for s, e in zip(starts, ends):
        silences.append({"start": s, "end": e})
    return silences


def get_duration(video_path: str) -> float:
    cmd = ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", video_path]
    out = subprocess.run(cmd, capture_output=True, text=True).stdout
    return float(json.loads(out)["format"]["duration"])


def silence_to_keep(silences: list[dict], total_dur: float, pad_s: float = 0.05) -> list[dict]:
    """Invert silence list → keep (speech) segments."""
    events = []
    pos = 0.0
    for s in silences:
        seg_start = pos
        seg_end   = s["start"] + pad_s          # keep tiny breath at start of silence
        if seg_end - seg_start > 0.05:
            events.append({"start": seg_start, "end": seg_end})
        pos = max(pos, s["end"] - pad_s)        # resume a bit before silence ends
    if total_dur - pos > 0.05:
        events.append({"start": pos, "end": total_dur})
    return events
