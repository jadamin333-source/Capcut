"""Build CapCut draft folder from keep-segments + subtitle segments."""
import json, uuid, time, shutil
from pathlib import Path

# CapCut time unit: microseconds
def us(seconds: float) -> int:
    return int(seconds * 1_000_000)


def new_id() -> str:
    return uuid.uuid4().hex.upper()


def make_draft(
    video_path: str,
    keep_segs: list[dict],
    subtitle_segs: list[dict],
    draft_root: Path,
    draft_name: str = "capcut_agent_draft",
) -> Path:
    """
    Creates a CapCut draft directory compatible with CapCut for Windows/Mac.
    Returns the draft folder path.
    """
    video_path = Path(video_path).resolve()
    total_keep_us = sum(us(s["end"] - s["start"]) for s in keep_segs)

    draft_dir = draft_root / draft_name
    draft_dir.mkdir(parents=True, exist_ok=True)

    # Copy source video into draft
    media_dir = draft_dir / "resources" / "video"
    media_dir.mkdir(parents=True, exist_ok=True)
    dst_video = media_dir / video_path.name
    if not dst_video.exists():
        shutil.copy2(video_path, dst_video)

    video_id   = new_id()
    material_id = new_id()
    track_id   = new_id()
    subtitle_track_id = new_id()

    # Build video segments (clips)
    segments   = []
    timeline_pos = 0
    for seg in keep_segs:
        seg_dur = us(seg["end"] - seg["start"])
        segments.append({
            "id": new_id(),
            "material_id": material_id,
            "target_timerange": {"start": timeline_pos, "duration": seg_dur},
            "source_timerange": {"start": us(seg["start"]), "duration": seg_dur},
            "speed": 1.0,
            "volume": 1.0,
            "clip": {"alpha": 1.0, "flip": {"horizontal": False, "vertical": False},
                     "rotation": 0.0, "scale": {"x": 1.0, "y": 1.0},
                     "transform": {"x": 0.0, "y": 0.0}},
            "extra_material_refs": [],
            "enable_adjust": True,
        })
        timeline_pos += seg_dur

    # Build subtitle segments mapped to timeline
    # We need to map source time → timeline time for subtitles
    def source_to_timeline(src_start: float, src_end: float) -> tuple[int, int] | None:
        """Map source video time range onto the output timeline."""
        tl_pos = 0
        result_start = None
        result_end   = None
        for seg in keep_segs:
            seg_src_start = seg["start"]
            seg_src_end   = seg["end"]
            seg_dur_us    = us(seg_src_end - seg_src_start)

            overlap_start = max(src_start, seg_src_start)
            overlap_end   = min(src_end,   seg_src_end)

            if overlap_end > overlap_start:
                off_start = us(overlap_start - seg_src_start)
                off_end   = us(overlap_end   - seg_src_start)
                if result_start is None:
                    result_start = tl_pos + off_start
                result_end = tl_pos + off_end

            tl_pos += seg_dur_us

        if result_start is not None and result_end is not None and result_end > result_start:
            return result_start, result_end
        return None

    sub_segs_built = []
    sub_materials  = []
    for sub in subtitle_segs:
        mapped = source_to_timeline(sub["start"], sub["end"])
        if mapped is None:
            continue
        tl_start, tl_end = mapped
        text_id   = new_id()
        sub_seg_id = new_id()
        sub_materials.append({
            "id": text_id,
            "type": "text",
            "content": sub["text"],
            "font_size": 8.0,
            "text_color": "#FFFFFF",
            "alignment": 1,
            "bold": False,
            "italic": False,
            "underline": False,
            "border_width": 0.08,
            "border_color": "#000000",
        })
        sub_segs_built.append({
            "id": sub_seg_id,
            "material_id": text_id,
            "target_timerange": {"start": tl_start, "duration": tl_end - tl_start},
            "source_timerange": {"start": 0, "duration": tl_end - tl_start},
            "layer_index": 1,
        })

    draft = {
        "id": new_id(),
        "name": draft_name,
        "version": 360000,
        "fps": 30.0,
        "duration": total_keep_us,
        "ratio": "original",
        "create_time": int(time.time()),
        "update_time": int(time.time()),
        "canvas_config": {
            "height": 1080,
            "width":  1920,
            "ratio": "original",
        },
        "materials": {
            "videos": [{
                "id": material_id,
                "type": "video",
                "path": str(dst_video),
                "duration": us(keep_segs[-1]["end"] if keep_segs else 0),
                "width": 1920,
                "height": 1080,
                "fps": 30.0,
            }],
            "texts": sub_materials,
            "audios": [],
            "effects": [],
            "transitions": [],
            "stickers": [],
        },
        "tracks": [
            {
                "id": track_id,
                "type": "video",
                "attribute": 0,
                "flag": 0,
                "segments": segments,
            },
            {
                "id": subtitle_track_id,
                "type": "text",
                "attribute": 0,
                "flag": 0,
                "segments": sub_segs_built,
            },
        ],
        "extra_info": None,
        "canvas_settings": [],
    }

    draft_info = {
        "draft_id":           draft["id"],
        "draft_name":         draft_name,
        "draft_fold_path":    str(draft_dir),
        "draft_timeline_ms":  total_keep_us // 1000,
        "tm_duration":        total_keep_us,
        "cut_count":          len(keep_segs),
        "subtitle_count":     len(sub_segs_built),
    }

    (draft_dir / "draft_content.json").write_text(
        json.dumps(draft, ensure_ascii=False, indent=2)
    )
    (draft_dir / "draft_info.json").write_text(
        json.dumps(draft_info, ensure_ascii=False, indent=2)
    )

    return draft_dir
