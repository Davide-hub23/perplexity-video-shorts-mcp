---
name: youtube-short-creator
description: Analyze YouTube videos and live streams, identify the strongest short-form moments, and prepare captioned vertical Shorts with the YouTube Shorts MCP tools.
---

# YouTube Short Creator

Use the connected YouTube Shorts MCP server to analyze a public YouTube video or live stream and prepare vertical, captioned Shorts.

## Workflow

1. Call `analyze_youtube_video` with the YouTube URL. Default to at most 3 candidates and clip lengths between 25 and 45 seconds.
2. For live streams, capture only the requested 30–1200 second window and state this limitation clearly.
3. Prefer existing YouTube subtitles. Fall back to local Whisper transcription only when captions are unavailable.
4. Select non-overlapping moments with a clear opening, one complete idea, and a satisfying ending.
5. Call `render_youtube_shorts` only with the selected zero-based indices and returned job ID.
6. Return download URLs when available. Explain that the fixed center crop and automatic captions may require manual review.

## Efficiency

- Avoid full-transcript output unless requested.
- Render only the clips explicitly selected.
- Do not use paid external video-generation services.
- Process only content the user is authorized to download and publish.
