---
name: perplexity-video-shorts
description: Analyze YouTube videos or live streams and create polished vertical Shorts with subtitles using the connected Video Shorts MCP server.
---

# Perplexity Video Shorts

Use the connected `Perplexity Video Shorts` MCP server to analyze YouTube content and render Shorts. This skill describes how to use the tools; it does not replace or host the MCP server.

## Workflow

1. When the user provides a YouTube URL and asks for analysis or Shorts, call `analyze_youtube_video` with that URL. Use no more than 3 candidates by default and a clip length around 25–45 seconds.
2. For a live stream, explain that the tool captures only the requested window. Use `capture_live_seconds` from 30 to 1200 seconds; do not imply it can analyze an indefinite live stream.
3. Select moments with a clear opening, one complete idea, and a satisfying ending. Avoid overlapping clips and explain briefly why each moment works.
4. If the user asks to create the videos, call `render_youtube_shorts` with the returned `job_id` and only the selected zero-based `clip_indices`. Do not render every candidate unless requested.
5. Return the download URLs when present. If only local file paths are returned, explain that the MCP server needs a public HTTPS `PUBLIC_BASE_URL` to provide browser-downloadable links.
6. Mention that automatic captions should be reviewed and the current framing uses a fixed center crop.

## Cost and privacy

- Prefer existing YouTube subtitles. If unavailable, transcription runs locally through Whisper.
- Do not request external video-generation services; rendering is done locally with FFmpeg.
- Keep tool calls focused: return only the selected moments and render only requested clips.
- Process only content the user is permitted to download, edit, and publish.
