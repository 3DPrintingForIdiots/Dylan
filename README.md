# Dylan

Claude Code skills.

## /watch

`.claude/skills/watch/` lets Claude watch a video, either a local file or a URL. It extracts timestamped frames, labeled contact sheets and a transcript, then merges them into a single `timeline.md`.

```bash
python3 .claude/skills/watch/scripts/watch.py <file-or-url> --out ./watch_out
```

- Required: `ffmpeg`.
- Optional: `pip install yt-dlp Pillow faster-whisper`.
- For Gemini transcription, or for Gemini watching a YouTube URL directly with `--remote`, set `GEMINI_API_KEY`.

To use the skill in every project, copy the folder to `~/.claude/skills/watch`.
