#!/usr/bin/env bash
# One-time setup for local mode: builds .venv next to this file with a modern
# Python, yt-dlp (+ deno for YouTube), faster-whisper, Pillow and a static
# ffmpeg/ffprobe. Needs no Homebrew and no sudo. watch.py uses .venv by itself.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
V="$HERE/.venv"

if ! command -v uv >/dev/null 2>&1; then
  python3 -m pip install --user -q uv
  export PATH="$(python3 -m site --user-base)/bin:$PATH"
fi

uv venv -q --python 3.12 "$V"
# av<16: faster-whisper 1.2.x passes metadata_errors= to av.open, which av 16+ removed.
uv pip install -q --python "$V/bin/python" \
  "yt-dlp[default]" deno faster-whisper "av<16" Pillow static-ffmpeg

"$V/bin/python" -c "import static_ffmpeg; static_ffmpeg.add_paths()" >/dev/null
for t in ffmpeg ffprobe; do
  ln -sf "$("$V/bin/python" -c "import static_ffmpeg.run as r; print(r.get_or_fetch_platform_executables_else_raise()[0 if '$t'=='ffmpeg' else 1])")" "$V/bin/$t"
done
"$V/bin/ffmpeg" -version | head -1
"$V/bin/yt-dlp" --version
echo "watch: local mode ready ($V)"
