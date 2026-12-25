"""Every ffmpeg call. Uploaded files are untrusted, so inputs are limited to local video containers."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from functools import lru_cache
from pathlib import Path
from typing import Any

from .plan import ASPECTS

FONTS = Path(__file__).parent / "fonts"
FPS = 30
MAX_SEGMENTS = 80
# A renamed playlist (m3u8, concat, ...) could make ffmpeg open other files or URLs: block it at the demuxer.
_SAFE_INPUT = ["-protocol_whitelist", "file", "-format_whitelist", "mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,avi"]


class FfmpegError(RuntimeError):
    pass


def available() -> bool:
    return bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))


def _threads() -> str:
    # The server also runs other services, so one render never takes every core.
    return os.environ.get("NANA_VIDEO_THREADS", "2")


def _run(args: list[str], timeout: int = 900, cwd: Path | None = None) -> str:
    cmd = ["ffmpeg", "-hide_banner", "-nostdin", "-y", "-threads", _threads(), "-filter_threads", _threads(), *args]
    if shutil.which("nice"):
        cmd = ["nice", "-n", "15", *cmd]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=timeout, cwd=cwd)  # noqa: S603
    except subprocess.TimeoutExpired as e:
        raise FfmpegError("timeout") from e
    if proc.returncode:
        raise FfmpegError(proc.stderr[-800:])
    return proc.stderr


def probe(path: Path) -> dict[str, Any]:
    cmd = ["ffprobe", "-v", "error", *_SAFE_INPUT, "-show_entries",
           "format=duration:stream=codec_type,width,height,color_transfer,duration:stream_side_data=rotation:"
           "stream_disposition=attached_pic", "-of", "json", str(path)]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=60)  # noqa: S603
        data = json.loads(proc.stdout or "{}")
    except (subprocess.TimeoutExpired, json.JSONDecodeError) as e:
        raise FfmpegError("unreadable") from e
    streams = data.get("streams") or []
    video = next((s for s in streams if s.get("codec_type") == "video"
                  and not (s.get("disposition") or {}).get("attached_pic")), None)
    duration = float((data.get("format") or {}).get("duration") or (video or {}).get("duration") or 0)
    if proc.returncode or video is None or duration <= 0:
        raise FfmpegError("unreadable")
    width, height = int(video.get("width") or 0), int(video.get("height") or 0)
    rotation = next((int(float(d.get("rotation") or 0)) for d in video.get("side_data_list") or [] if "rotation" in d), 0)
    if abs(rotation) % 180 == 90:
        width, height = height, width
    return {
        "duration": duration, "width": width, "height": height,
        "has_audio": any(s.get("codec_type") == "audio" for s in streams),
        "hdr": video.get("color_transfer") in ("arib-std-b67", "smpte2084"),
    }


def silences(path: Path, noise_db: int = -35, min_s: float = 0.6) -> list[tuple[float, float]]:
    log = _run([*_SAFE_INPUT, "-i", str(path), "-vn", "-af", f"silencedetect=noise={noise_db}dB:d={min_s}", "-f", "null", "-"])
    out: list[tuple[float, float]] = []
    start: float | None = None
    for kind, value in re.findall(r"silence_(start|end): (-?[\d.]+)", log):
        if kind == "start":
            start = max(0.0, float(value))
        elif start is not None:
            out.append((start, float(value)))
            start = None
    if start is not None:
        out.append((start, float("inf")))
    return out


def speech_audio(path: Path, out: Path) -> None:
    _run([*_SAFE_INPUT, "-i", str(path), "-vn", "-ac", "1", "-ar", "16000", "-c:a", "libmp3lame", "-b:a", "32k", str(out)])


def cut_silence(start: float, end: float, gaps: list[tuple[float, float]], pad: float = 0.12) -> list[tuple[float, float]]:
    """Parts of start..end left after removing silent gaps, keeping a little air around speech."""
    keep, cur = [], start
    for a, b in gaps:
        a, b = max(a + pad, start), min(b - pad, end)
        if b - a < 0.25:
            continue
        if a - cur >= 0.2:
            keep.append((cur, a))
        cur = max(cur, b)
    if end - cur >= 0.2:
        keep.append((cur, end))
    return keep


def fit_length(segments: list[dict[str, Any]], target: float) -> list[dict[str, Any]]:
    """Shorten to `target` seconds. Every clip keeps a share, so the last clip is not simply dropped."""
    total = sum(s["end"] - s["start"] for s in segments)
    if target <= 0 or total <= target + 0.5:
        return segments
    lengths: dict[int, float] = {}
    for s in segments:
        lengths[s["clip"]] = lengths.get(s["clip"], 0.0) + s["end"] - s["start"]
    budget: dict[int, float] = {}
    left, todo = target, sorted(lengths, key=lambda c: lengths[c])
    while todo:  # short clips stay whole; what they do not use goes to the longer ones
        clip = todo.pop(0)
        budget[clip] = min(lengths[clip], left / (len(todo) + 1))
        left -= budget[clip]
    out = []
    for s in segments:
        take = min(s["end"] - s["start"], budget[s["clip"]])
        if take >= 0.2:
            out.append({**s, "end": s["start"] + take})
        budget[s["clip"]] -= take
    return out


def output_size(aspect: str, width: int, height: int) -> tuple[int, int]:
    if aspect in ASPECTS:
        return ASPECTS[aspect]
    scale = min(1.0, 1920 / max(width, height, 1))
    return max(2, int(width * scale) // 2 * 2), max(2, int(height * scale) // 2 * 2)


@lru_cache(maxsize=1)
def _can_tonemap() -> bool:
    out = subprocess.run(["ffmpeg", "-hide_banner", "-filters"], capture_output=True, text=True, timeout=30).stdout  # noqa: S603,S607
    return " zscale " in out and " tonemap " in out


def _picture(width: int, height: int, fit: str, hdr: bool) -> str:
    head = ""
    if hdr and _can_tonemap():  # iPhones record HDR by default; without this the colours come out grey
        head = "zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,tonemap=hable,zscale=t=bt709:m=bt709:r=tv,"
    head += "format=yuv420p"
    if fit == "crop":
        return (f"[0:v:0]{head},scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},"
                f"setsar=1,fps={FPS}[v]")
    small_w, small_h = width // 8 * 2, height // 8 * 2
    return (f"[0:v:0]{head},fps={FPS},split[a][b];"
            f"[a]scale={small_w}:{small_h}:force_original_aspect_ratio=increase,crop={small_w}:{small_h},gblur=sigma=12,"
            f"eq=brightness=-0.08,scale={width}:{height},setsar=1[bg];"
            f"[b]scale={width}:{height}:force_original_aspect_ratio=decrease:force_divisible_by=2,setsar=1[fg];"
            f"[bg][fg]overlay=(W-w)/2:(H-h)/2[v]")


def render_segment(src: Path, seg: dict[str, Any], out: Path, size: tuple[int, int], fit: str, speed: float,
                   has_audio: bool, hdr: bool) -> None:
    length = seg["end"] - seg["start"]
    graph = _picture(size[0], size[1], fit, hdr)
    if speed != 1:
        graph += f";[v]setpts=PTS/{speed},fps={FPS}[vo]"
    else:
        graph += ";[v]null[vo]"
    args = [*_SAFE_INPUT, "-ss", f"{seg['start']:.3f}", "-t", f"{length:.3f}", "-i", str(src)]
    if has_audio:
        # Short fades hide the click where two parts meet.
        graph += (f";[0:a:0]aresample=48000,aformat=channel_layouts=stereo,atempo={speed},"
                  f"afade=t=in:d=0.02,afade=t=out:st={max(0.0, length / speed - 0.02):.3f}:d=0.02,apad[ao]")
        audio = "[ao]"
    else:
        args += ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]
        audio = "1:a"
    _run([*args, "-filter_complex", graph, "-map", "[vo]", "-map", audio, "-t", f"{length / speed:.3f}",
          "-c:v", "libx264", "-preset", "ultrafast", "-crf", "16", "-pix_fmt", "yuv420p", "-c:a", "pcm_s16le", str(out)])


def join(parts: list[Path], ass: Path | None, out: Path, mute: bool, loud: bool) -> None:
    work = out.parent
    listing = work / "parts.txt"
    listing.write_text("".join(f"file '{p.name}'\n" for p in parts))
    args = ["-f", "concat", "-safe", "1", "-i", listing.name]
    if ass is not None:
        args += ["-vf", f"ass={ass.name}:fontsdir=fonts"]
        fonts = work / "fonts"
        if not fonts.exists():
            shutil.copytree(FONTS, fonts)
    if mute:
        args += ["-an"]
    else:
        args += (["-af", "loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000"] if loud else []) + ["-c:a", "aac", "-b:a", "160k"]
    _run([*args, "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p", "-movflags", "+faststart",
          "-map_metadata", "-1", out.name], timeout=1800, cwd=work)


# --------------------------------------------------------------------------- text
def _clock(t: float) -> str:
    cs = max(0, int(round(t * 100)))
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def _escape(text: str) -> str:
    # Backslash and braces start ASS commands.
    return text.replace("\\", "/").replace("{", "(").replace("}", ")").replace("\n", " ")


def captions(transcripts: dict[int, list[dict[str, Any]]], segments: list[dict[str, Any]], speed: float,
             words: int = 7) -> list[dict[str, Any]]:
    """Move transcript lines from clip time to finished-video time, in lines of at most `words` words."""
    out, offset = [], 0.0
    for seg in segments:
        for line in transcripts.get(seg["video"], []):
            tokens = line["text"].split()
            length = line["end"] - line["start"]
            if not tokens or length <= 0:
                continue
            groups = max(1, -(-len(tokens) // words))
            size = -(-len(tokens) // groups)
            for i in range(0, len(tokens), size):
                a = line["start"] + length * i / len(tokens)
                b = line["start"] + length * min(len(tokens), i + size) / len(tokens)
                middle = (a + b) / 2  # a line belongs to one part only, so it never shows twice
                if not seg["start"] <= middle < seg["end"]:
                    continue
                start = offset + (max(a, seg["start"]) - seg["start"]) / speed
                end = offset + (min(b, seg["end"]) - seg["start"]) / speed
                out.append({"start": start, "end": max(end, start + 0.3), "text": " ".join(tokens[i:i + size])})
        offset += (seg["end"] - seg["start"]) / speed
    for a, b in zip(out, out[1:]):
        a["end"] = min(a["end"], b["start"])
    return [c for c in out if c["end"] - c["start"] >= 0.1]


def write_ass(path: Path, size: tuple[int, int], texts: list[dict[str, Any]], lines: list[dict[str, Any]], total: float) -> bool:
    """Write overlay texts and subtitles. False when there is nothing to draw."""
    width, height = size
    unit = min(width, height) / 1080
    font = "Be Vietnam Pro ExtraBold"

    def style(name: str, px: int, colour: str, border: int, outline: float, back: str, align: int) -> str:
        return (f"Style: {name},{font},{int(px * unit)},{colour},{colour},{back},{back},0,0,0,0,100,100,0,0,{border},"
                f"{outline * unit:.1f},0,{align},{int(70 * unit)},{int(70 * unit)},{int(height * 0.1)},1")

    align = {"top": 8, "center": 5, "bottom": 2}
    head = [
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {width}", f"PlayResY: {height}", "WrapStyle: 0",
        "ScaledBorderAndShadow: yes", "", "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
        "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, "
        "MarginR, MarginV, Encoding",
        style("title", 108, "&H00FFFFFF", 1, 6, "&H00201810", 8),
        style("price", 136, "&H00FFFFFF", 3, 16, "&H002B2BE0", 8),
        style("plain", 68, "&H00FFFFFF", 1, 5, "&H00201810", 8),
        style("caption", 74, "&H00FFFFFF", 3, 12, "&H50000000", 2),
        "", "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    events = []
    for t in texts:
        start, end = t["start"], min(total, t["end"] if t["end"] is not None else total)
        if end - start < 0.2:
            continue
        # Subtitles own the bottom line, so a bottom text sits above them.
        margin = int(height * 0.26) if t["position"] == "bottom" and lines else 0
        events.append(f"Dialogue: 1,{_clock(start)},{_clock(end)},{t['style']},,0,0,{margin},,"
                      f"{{\\an{align[t['position']]}\\fad(150,150)}}{_escape(t['text'])}")
    events += [f"Dialogue: 0,{_clock(c['start'])},{_clock(min(c['end'], total))},caption,,0,0,0,,{_escape(c['text'])}"
               for c in lines if c["start"] < total]
    path.write_text("\n".join(head + events) + "\n", encoding="utf-8")
    return bool(events)
