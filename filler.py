"""Detect filler words / NG phrases from ASR segments and mark cut ranges."""

FILLER_WORDS = {
    "어", "음", "그", "저", "뭐", "아", "이제", "그래서", "그리고",
    "근데", "뭔가", "사실", "일단", "약간", "진짜", "그냥",
    "어어", "음음", "아아",
}

NG_PHRASES = [
    "다시", "잠깐만", "잠시만", "아 잠깐", "끊고", "다시 해",
    "다시 말", "처음부터", "cut", "컷", "ng", "엔지",
]


def find_fillers(segments: list[dict], words: list[dict]) -> list[dict]:
    """Return list of {start, end, reason} for regions to cut."""
    cuts = []

    # word-level filler detection
    for w in words:
        if w["word"].strip() in FILLER_WORDS:
            cuts.append({"start": w["start"], "end": w["end"], "reason": f"filler:{w['word'].strip()}"})

    # segment-level NG phrase detection
    for seg in segments:
        text_lower = seg["text"].lower()
        for phrase in NG_PHRASES:
            if phrase in text_lower:
                cuts.append({"start": seg["start"], "end": seg["end"], "reason": f"ng:{phrase}"})
                break

    # merge overlapping / adjacent cuts (within 0.1s)
    cuts.sort(key=lambda x: x["start"])
    merged = []
    for c in cuts:
        if merged and c["start"] <= merged[-1]["end"] + 0.1:
            merged[-1]["end"]    = max(merged[-1]["end"], c["end"])
            merged[-1]["reason"] = merged[-1]["reason"] + "+" + c["reason"]
        else:
            merged.append(dict(c))
    return merged


def apply_cuts(keep_segs: list[dict], cut_ranges: list[dict]) -> list[dict]:
    """Remove cut_ranges from keep_segs, return refined keep list."""
    result = []
    for seg in keep_segs:
        current = [seg]
        for cut in cut_ranges:
            next_segs = []
            for s in current:
                if cut["end"] <= s["start"] or cut["start"] >= s["end"]:
                    next_segs.append(s)
                else:
                    if s["start"] < cut["start"] - 0.02:
                        next_segs.append({"start": s["start"], "end": cut["start"]})
                    if cut["end"] + 0.02 < s["end"]:
                        next_segs.append({"start": cut["end"], "end": s["end"]})
            current = next_segs
        result.extend(current)
    return [s for s in result if s["end"] - s["start"] > 0.05]
