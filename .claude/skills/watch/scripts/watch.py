#!/usr/bin/env python3
"""Turn a video (local file or URL) into things Claude can read:
timestamped frames, labeled contact sheets, a timestamped transcript,
and one merged timeline.md.

Needs ffmpeg/ffprobe. Optional: yt-dlp (URLs and captions), Pillow
(labeled contact sheets), faster-whisper or openai-whisper (local
transcription), GEMINI_API_KEY (transcription through Gemini).

Usage:
  watch.py <video-file-or-url> [--out DIR] [--frames N] [--interval SEC]
           [--start SEC] [--end SEC] [--transcript auto|captions|whisper|gemini|none]
"""
import argparse
import base64
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request

# If the skill has its own venv (../.venv, see setup.sh), run under it and put
# its bin/ first on PATH so yt-dlp, deno, ffmpeg and ffprobe installed there are found.
_VENV = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".venv")
_VENV_PY = os.path.join(_VENV, "bin", "python")
if os.path.exists(_VENV_PY):
    os.environ["PATH"] = os.path.join(_VENV, "bin") + os.pathsep + os.environ.get("PATH", "")
    if os.path.realpath(sys.prefix) != os.path.realpath(_VENV):
        os.execv(_VENV_PY, [_VENV_PY, os.path.abspath(__file__)] + sys.argv[1:])

FRAME_WIDTH = 512        # px; enough to read on-screen text, cheap to view
SHEET_COLS = 4
SHEET_ROWS = 3


def log(msg):
    print(f"[watch] {msg}", file=sys.stderr)


def run(cmd, **kw):
    return subprocess.run(cmd, check=True, capture_output=True, text=True, **kw)


def fmt_ts(sec):
    sec = max(0, int(round(sec)))
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def parse_ts(text):
    parts = [float(p) for p in text.replace(",", ".").split(":")]
    total = 0.0
    for p in parts:
        total = total * 60 + p
    return total


# ---------------------------------------------------------------- source

def is_url(s):
    return re.match(r"^https?://", s) is not None


def fetch(url, workdir):
    """Download the video and any captions with yt-dlp."""
    if not shutil.which("yt-dlp"):
        sys.exit("yt-dlp is needed for URLs: pip install yt-dlp (or pass a local file)")
    log(f"downloading {url}")
    tmpl = os.path.join(workdir, "source.%(ext)s")
    cmd = ["yt-dlp", "--no-playlist", "-f", "bv*[height<=720]+ba/b[height<=720]/b",
           "--merge-output-format", "mp4", "-o", tmpl,
           "--write-subs", "--write-auto-subs", "--sub-langs", "en.*,en",
           "--sub-format", "vtt", "--convert-subs", "vtt",
           "--write-info-json", url]
    try:
        run(cmd)
    except subprocess.CalledProcessError as e:
        # Caption failures should not lose the video; retry without them.
        log("download with captions failed, retrying without captions")
        try:
            run(["yt-dlp", "--no-playlist", "-f", "bv*[height<=720]+ba/b[height<=720]/b",
                 "--merge-output-format", "mp4", "-o", tmpl, "--write-info-json", url])
        except subprocess.CalledProcessError:
            sys.exit(f"yt-dlp failed:\n{e.stderr[-2000:]}")
    videos = [p for p in glob.glob(os.path.join(workdir, "source.*"))
              if not p.endswith((".vtt", ".json", ".part"))]
    if not videos:
        sys.exit("yt-dlp produced no video file")
    info = {}
    infos = glob.glob(os.path.join(workdir, "source.info.json"))
    if infos:
        with open(infos[0]) as f:
            raw = json.load(f)
        info = {k: raw.get(k) for k in ("title", "uploader", "upload_date",
                                         "description", "webpage_url")}
    return videos[0], sorted(glob.glob(os.path.join(workdir, "source*.vtt"))), info


def probe(path):
    out = run(["ffprobe", "-v", "error", "-print_format", "json",
               "-show_format", "-show_streams", path]).stdout
    data = json.loads(out)
    duration = float(data["format"].get("duration") or 0)
    has_audio = any(s.get("codec_type") == "audio" for s in data["streams"])
    v = next((s for s in data["streams"] if s.get("codec_type") == "video"), {})
    return duration, has_audio, v.get("width"), v.get("height")


# ---------------------------------------------------------------- frames

def extract_frames(video, outdir, start, end, interval):
    fdir = os.path.join(outdir, "frames")
    os.makedirs(fdir, exist_ok=True)
    times = []
    t = start + interval / 2  # sample mid-interval, avoids black first frames
    while t < end:
        times.append(t)
        t += interval
    if not times:
        times = [start + (end - start) / 2]
    frames = []
    for t in times:
        name = f"frame_{int(t):05d}s_{int((t % 1) * 1000):03d}.jpg"
        path = os.path.join(fdir, name)
        try:
            run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.3f}", "-i", video,
                 "-frames:v", "1", "-vf", f"scale={FRAME_WIDTH}:-2", "-q:v", "4", path])
        except subprocess.CalledProcessError:
            continue
        if os.path.exists(path):
            frames.append((t, path))
    return frames


def contact_sheets(frames, outdir):
    """Grids of frames with the timestamp on each, so one image read covers 12 frames."""
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        log("Pillow not installed: skipping contact sheets (frames are still there)")
        return []
    sdir = os.path.join(outdir, "sheets")
    os.makedirs(sdir, exist_ok=True)
    font = None
    for fp in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
               "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
               "C:/Windows/Fonts/arialbd.ttf"):
        if os.path.exists(fp):
            font = ImageFont.truetype(fp, 22)
            break
    font = font or ImageFont.load_default()
    per = SHEET_COLS * SHEET_ROWS
    sheets = []
    for i in range(0, len(frames), per):
        chunk = frames[i:i + per]
        imgs = [Image.open(p).convert("RGB") for _, p in chunk]
        w = max(im.width for im in imgs)
        h = max(im.height for im in imgs)
        # Tall (phone) video: keep thumbnails small enough that a sheet stays readable.
        cols = SHEET_COLS if w >= h else min(6, len(imgs))
        rows = (len(imgs) + cols - 1) // cols
        sheet = Image.new("RGB", (cols * w, rows * h), "black")
        draw = ImageDraw.Draw(sheet)
        for j, ((t, _), im) in enumerate(zip(chunk, imgs)):
            x, y = (j % cols) * w, (j // cols) * h
            sheet.paste(im, (x, y))
            label = fmt_ts(t)
            box = draw.textbbox((x + 6, y + 6), label, font=font)
            draw.rectangle((box[0] - 4, box[1] - 4, box[2] + 4, box[3] + 4), fill="black")
            draw.text((x + 6, y + 6), label, fill="yellow", font=font)
        # Keep each sheet at a size a model can view without heavy downscaling.
        max_side = 2000
        if max(sheet.size) > max_side:
            scale = max_side / max(sheet.size)
            sheet = sheet.resize((int(sheet.width * scale), int(sheet.height * scale)))
        path = os.path.join(sdir, f"sheet_{len(sheets) + 1:02d}_{fmt_ts(chunk[0][0]).replace(':', '')}"
                                  f"-{fmt_ts(chunk[-1][0]).replace(':', '')}.jpg")
        sheet.save(path, quality=85)
        sheets.append((chunk[0][0], chunk[-1][0], path))
    return sheets


# ---------------------------------------------------------------- transcript

def parse_vtt(path):
    segs = []
    with open(path, encoding="utf-8", errors="replace") as f:
        blocks = f.read().split("\n\n")
    for b in blocks:
        lines = [l for l in b.strip().splitlines() if l.strip()]
        for i, l in enumerate(lines):
            m = re.match(r"([\d:.,]+)\s+-->\s+([\d:.,]+)", l)
            if m:
                text = " ".join(lines[i + 1:])
                text = re.sub(r"<[^>]+>", "", text).strip()
                if text:
                    segs.append((parse_ts(m.group(1)), parse_ts(m.group(2)), text))
                break
    # Auto-captions repeat rolling lines; drop exact repeats and prefix overlaps.
    out = []
    for s in segs:
        if out and (s[2] == out[-1][2] or out[-1][2].endswith(s[2])):
            continue
        if out and s[2].startswith(out[-1][2]):
            out[-1] = (out[-1][0], s[1], s[2])
            continue
        out.append(s)
    return out


def extract_audio(video, workdir, start, end):
    path = os.path.join(workdir, "audio.mp3")
    run(["ffmpeg", "-v", "error", "-y", "-ss", f"{start}", "-to", f"{end}", "-i", video,
         "-vn", "-ac", "1", "-ar", "16000", "-b:a", "32k", path])
    return path


def whisper_transcribe(audio, offset):
    try:
        from faster_whisper import WhisperModel
        model = WhisperModel(os.environ.get("WATCH_WHISPER_MODEL", "base"),
                             device="auto", compute_type="int8")
        segs, _ = model.transcribe(audio, vad_filter=True)
        return [(s.start + offset, s.end + offset, s.text.strip()) for s in segs]
    except ImportError:
        pass
    try:
        import whisper
        model = whisper.load_model(os.environ.get("WATCH_WHISPER_MODEL", "base"))
        res = model.transcribe(audio)
        return [(s["start"] + offset, s["end"] + offset, s["text"].strip())
                for s in res["segments"]]
    except ImportError:
        return None


def gemini_transcribe(audio, offset):
    key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not key:
        return None
    size = os.path.getsize(audio)
    if size > 19 * 1024 * 1024:
        log("audio over Gemini's inline limit; use --start/--end to watch a shorter span")
        return None
    model = os.environ.get("WATCH_GEMINI_MODEL", "gemini-2.5-flash")
    with open(audio, "rb") as f:
        b64 = base64.b64encode(f.read()).decode()
    prompt = ("Transcribe this audio verbatim. Output one line per utterance, "
              "formatted exactly as [MM:SS] text, with timestamps from the start "
              "of the audio. Mark non-speech sounds in parentheses, e.g. (music). "
              "Output nothing else.")
    body = {"contents": [{"parts": [
        {"inline_data": {"mime_type": "audio/mp3", "data": b64}},
        {"text": prompt}]}]}
    req = urllib.request.Request(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "x-goog-api-key": key})
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            data = json.load(r)
    except Exception as e:  # report and fall through to "no transcript"
        log(f"Gemini request failed: {e}")
        return None
    text = "".join(p.get("text", "") for c in data.get("candidates", [])
                   for p in c.get("content", {}).get("parts", []))
    segs = []
    for line in text.splitlines():
        m = re.match(r"\s*\[(\d+:\d{2}(?::\d{2})?)\]\s*(.+)", line)
        if m:
            t = parse_ts(m.group(1)) + offset
            segs.append([t, t, m.group(2).strip()])
    for i, s in enumerate(segs):
        s[1] = segs[i + 1][0] if i + 1 < len(segs) else s[0] + 5
    return [tuple(s) for s in segs]


def get_transcript(mode, video, vtts, has_audio, workdir, start, end):
    """Returns (segments or None, source description)."""
    if mode in ("auto", "captions") and vtts:
        # Prefer manual subs over auto ("source.en.vtt" sorts before "source.en-orig").
        segs = parse_vtt(vtts[0])
        segs = [s for s in segs if s[1] >= start and s[0] <= end]
        if segs:
            return segs, f"captions ({os.path.basename(vtts[0])})"
    if mode == "captions":
        return None, "no captions available"
    if mode == "none":
        return None, "skipped (--transcript none)"
    if not has_audio:
        return None, "video has no audio track"
    audio = extract_audio(video, workdir, start, end)
    if mode in ("auto", "whisper"):
        log("transcribing with local whisper (if installed)")
        segs = whisper_transcribe(audio, start)
        if segs is not None:
            return segs, "local whisper"
        if mode == "whisper":
            return None, "whisper not installed (pip install faster-whisper)"
    if mode in ("auto", "gemini"):
        log("transcribing with Gemini (if GEMINI_API_KEY is set)")
        segs = gemini_transcribe(audio, start)
        if segs is not None:
            return segs, "Gemini"
    return None, ("no transcriber available: install faster-whisper, or set "
                  "GEMINI_API_KEY, or use a URL that has captions")


REMOTE_PROMPT = """You are watching this video for someone who cannot see or hear it.
Produce a timestamped log of the whole video. For every beat (a new scene, slide,
step, screen, or roughly every 15-30 seconds), output:

[MM:SS] SAID: <what is spoken, verbatim where you can, else marked (paraphrase)>
[MM:SS] SHOWN: <what is on screen: text, code, settings, numbers, part names,
diagrams, wiring, UI, what the hands are doing>

Copy on-screen text, numbers, part numbers and settings exactly. If something is
unreadable, write (unreadable) rather than guessing. Do not add commentary,
introduction or summary. Cover the video from start to end."""


def gemini_watch_url(url, start, end):
    """Have Gemini watch a public YouTube URL directly (no download needed)."""
    key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not key:
        sys.exit("--remote needs GEMINI_API_KEY (free key: https://aistudio.google.com/apikey)")
    model = os.environ.get("WATCH_GEMINI_MODEL", "gemini-2.5-flash")
    part = {"file_data": {"file_uri": url, "mime_type": "video/*"}}
    if start or end:
        vm = {"start_offset": f"{int(start)}s"}
        if end:
            vm["end_offset"] = f"{int(end)}s"
        part["video_metadata"] = vm
    body = {"contents": [{"parts": [part, {"text": REMOTE_PROMPT}]}]}
    req = urllib.request.Request(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "x-goog-api-key": key})
    log(f"asking {model} to watch {url}")
    try:
        with urllib.request.urlopen(req, timeout=900) as r:
            data = json.load(r)
    except urllib.error.HTTPError as e:
        sys.exit(f"Gemini error {e.code}: {e.read().decode()[:1500]}")
    return "".join(p.get("text", "") for c in data.get("candidates", [])
                   for p in c.get("content", {}).get("parts", [])), model


def remote_main(a, outdir):
    text, model = gemini_watch_url(a.source, a.start, a.end)
    if not text.strip():
        sys.exit("Gemini returned nothing (video private, age-restricted or too long?)")
    path = os.path.join(outdir, "timeline.md")
    with open(path, "w") as f:
        f.write("# Video timeline (remote)\n\n"
                f"- Source: {a.source}\n"
                f"- Watched by: {model}, not by frame extraction. The SAID/SHOWN log below "
                "is that model's account: treat quotes and read-off numbers as stated by "
                "the log, and spot-check anything critical.\n"
                "- No local frames, so there is nothing to open with Read.\n\n"
                "## Timeline\n\n" + text.strip() + "\n")
    print(json.dumps({"out_dir": outdir, "timeline": path, "mode": "remote",
                      "model": model}, indent=2))


# ---------------------------------------------------------------- output

def write_outputs(outdir, src, info, duration, dims, start, end, interval,
                  frames, sheets, segs, tsource):
    if segs:
        with open(os.path.join(outdir, "transcript.txt"), "w") as f:
            for s, _, t in segs:
                f.write(f"[{fmt_ts(s)}] {t}\n")
    lines = ["# Video timeline", "",
             f"- Source: {src}"]
    for k in ("title", "uploader", "upload_date", "webpage_url"):
        if info.get(k):
            lines.append(f"- {k.replace('_', ' ').title()}: {info[k]}")
    lines += [f"- Duration: {fmt_ts(duration)} ({duration:.1f}s), {dims[0]}x{dims[1]}",
              f"- Watched span: {fmt_ts(start)}-{fmt_ts(end)}",
              f"- Frames: {len(frames)}, one every {interval:.1f}s "
              f"(anything shorter than that between frames can be missed)",
              f"- Transcript: {tsource}", ""]
    if info.get("description"):
        lines += ["## Description (from the uploader)", "", info["description"].strip(), ""]
    if sheets:
        lines += ["## Contact sheets (read these first: 12 labeled frames each)", ""]
        lines += [f"- {fmt_ts(a)}-{fmt_ts(b)}: {p}" for a, b, p in sheets]
        lines.append("")
    lines += ["## Timeline", "",
              "Each frame line is a file to open with Read; the speech lines under it "
              "are what was said until the next frame.", ""]
    segs = segs or []
    si = 0
    for i, (t, p) in enumerate(frames):
        nxt = frames[i + 1][0] if i + 1 < len(frames) else float("inf")
        lines.append(f"### {fmt_ts(t)}  frame: {p}")
        said = []
        while si < len(segs) and segs[si][0] < nxt:
            said.append(f"- [{fmt_ts(segs[si][0])}] \"{segs[si][2]}\"")
            si += 1
        lines += said or ["- (no speech in this span)" if segs else "- (no transcript)"]
        lines.append("")
    path = os.path.join(outdir, "timeline.md")
    with open(path, "w") as f:
        f.write("\n".join(lines))
    return path


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("source", help="video file path or URL")
    ap.add_argument("--out", help="output folder (default: a new temp folder)")
    ap.add_argument("--frames", type=int, default=40,
                    help="target number of frames for the span (default 40)")
    ap.add_argument("--interval", type=float,
                    help="seconds between frames (overrides --frames)")
    ap.add_argument("--start", type=float, default=0.0, help="start of span, seconds")
    ap.add_argument("--end", type=float, help="end of span, seconds")
    ap.add_argument("--transcript", default="auto",
                    choices=["auto", "captions", "whisper", "gemini", "none"])
    ap.add_argument("--remote", action="store_true",
                    help="have Gemini watch a public YouTube URL itself instead of "
                         "downloading (for when YouTube is unreachable or yt-dlp fails)")
    a = ap.parse_args()

    if a.remote:
        if not is_url(a.source):
            sys.exit("--remote takes a YouTube URL")
        outdir = os.path.abspath(a.out or tempfile.mkdtemp(prefix="watch_"))
        os.makedirs(outdir, exist_ok=True)
        remote_main(a, outdir)
        return

    for tool in ("ffmpeg", "ffprobe"):
        if not shutil.which(tool):
            sys.exit(f"{tool} is required (install ffmpeg)")

    outdir = os.path.abspath(a.out or tempfile.mkdtemp(prefix="watch_"))
    os.makedirs(outdir, exist_ok=True)
    workdir = os.path.join(outdir, "work")
    os.makedirs(workdir, exist_ok=True)

    vtts, info = [], {}
    if is_url(a.source):
        video, vtts, info = fetch(a.source, workdir)
    else:
        video = os.path.abspath(a.source)
        if not os.path.exists(video):
            sys.exit(f"no such file: {video}")
        # Pick up a sidecar subtitle file next to a local video.
        stem = os.path.splitext(video)[0]
        vtts = sorted(glob.glob(glob.escape(stem) + "*.vtt"))

    duration, has_audio, w, h = probe(video)
    start = max(0.0, a.start)
    end = min(a.end, duration) if a.end else duration
    if end <= start:
        sys.exit(f"empty span: start {start}s, end {end}s, duration {duration:.1f}s")
    span = end - start
    interval = a.interval or max(1.0, span / max(1, a.frames))

    log(f"{fmt_ts(span)} span, one frame every {interval:.1f}s")
    frames = extract_frames(video, outdir, start, end, interval)
    sheets = contact_sheets(frames, outdir)
    segs, tsource = get_transcript(a.transcript, video, vtts, has_audio, workdir, start, end)
    timeline = write_outputs(outdir, a.source, info, duration, (w, h), start, end,
                             interval, frames, sheets, segs, tsource)

    print(json.dumps({
        "out_dir": outdir,
        "timeline": timeline,
        "contact_sheets": [p for _, _, p in sheets],
        "frame_count": len(frames),
        "interval_seconds": round(interval, 2),
        "duration_seconds": round(duration, 1),
        "transcript": tsource,
        "transcript_file": os.path.join(outdir, "transcript.txt") if segs else None,
        "video_file": video,
    }, indent=2))


if __name__ == "__main__":
    main()
