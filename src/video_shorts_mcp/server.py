from __future__ import annotations

import hmac
import os
import re
import asyncio
from typing import Any

from mcp.server.fastmcp import FastMCP

from .core import SHORTS_DIR, analyze_video, render_shorts


mcp = FastMCP(
    "Perplexity Video Shorts",
    instructions=(
        "Analizza video YouTube o una finestra di una live e crea Shorts verticali con sottotitoli. "
        "Per risparmiare crediti, usa prima analyze_youtube_video e poi render_youtube_shorts "
        "solo sugli indici selezionati. L'elaborazione avviene localmente."
    ),
    host=os.getenv("MCP_HOST", "0.0.0.0"),
    port=int(os.getenv("MCP_PORT", "8000")),
    stateless_http=True,
)


@mcp.tool()
def analyze_youtube_video(
    url: str,
    max_shorts: int = 3,
    clip_seconds: int = 35,
    capture_live_seconds: int = 300,
) -> dict[str, Any]:
    """Analizza un video YouTube o cattura una finestra di una live e propone i momenti migliori.

    Per le live, capture_live_seconds definisce quanti secondi registrare da quando il tool parte
    (minimo 30, massimo 1200). L'analisi usa i sottotitoli disponibili o Whisper in locale.
    """
    return analyze_video(url, max_shorts, clip_seconds, capture_live_seconds)


@mcp.tool()
def render_youtube_shorts(job_id: str, clip_indices: list[int] | None = None) -> dict[str, Any]:
    """Rende gli Shorts 9:16 con sottotitoli bruciati nel video per un job di analisi.

    clip_indices è una lista di indici zero-based restituiti da analyze_youtube_video;
    omettila per renderizzare tutti i segmenti proposti.
    """
    return render_shorts(job_id, clip_indices)


class BearerAuth:
    def __init__(self, app: Any, token: str):
        self.app = app
        self.token = token.encode("utf-8")

    async def __call__(self, scope: dict, receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = dict(scope.get("headers", []))
        authorization = headers.get(b"authorization", b"")
        supplied = authorization.removeprefix(b"Bearer ").strip()
        if not hmac.compare_digest(supplied, self.token):
            body = b'{"error":"unauthorized"}'
            await send({
                "type": "http.response.start",
                "status": 401,
                "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())],
            })
            await send({"type": "http.response.body", "body": body})
            return
        await self.app(scope, receive, send)


class ArtifactRoutes:
    def __init__(self, app: Any):
        self.app = app

    async def __call__(self, scope: dict, receive: Any, send: Any) -> None:
        path = scope.get("path", "")
        if scope["type"] != "http" or not path.startswith("/artifacts/"):
            await self.app(scope, receive, send)
            return
        match = re.fullmatch(
            r"/artifacts/([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})/clip-(\d+)/short\.mp4",
            path,
        )
        if scope.get("method") not in {"GET", "HEAD"} or not match:
            await self._respond(send, 404, b"Not found")
            return
        job_id, clip_number = match.groups()
        artifact = (SHORTS_DIR / job_id / f"clip-{clip_number}" / "short.mp4").resolve()
        if not artifact.is_relative_to(SHORTS_DIR.resolve()) or not artifact.is_file():
            await self._respond(send, 404, b"Not found")
            return
        size = artifact.stat().st_size
        headers = [
            (b"content-type", b"video/mp4"),
            (b"content-length", str(size).encode()),
            (b"content-disposition", f'attachment; filename="short-{clip_number}.mp4"'.encode()),
            (b"cache-control", b"private, max-age=3600"),
        ]
        await send({"type": "http.response.start", "status": 200, "headers": headers})
        if scope["method"] == "HEAD":
            await send({"type": "http.response.body", "body": b""})
            return
        with artifact.open("rb") as file:
            while chunk := await asyncio.to_thread(file.read, 64 * 1024):
                await send({"type": "http.response.body", "body": chunk, "more_body": True})
        await send({"type": "http.response.body", "body": b""})

    @staticmethod
    async def _respond(send: Any, status: int, body: bytes) -> None:
        await send({
            "type": "http.response.start",
            "status": status,
            "headers": [(b"content-type", b"text/plain"), (b"content-length", str(len(body)).encode())],
        })
        await send({"type": "http.response.body", "body": body})


def main() -> None:
    import uvicorn

    token = os.getenv("MCP_API_KEY", "")
    if len(token) < 32 or token == "replace-with-a-long-random-secret":
        raise SystemExit("Imposta MCP_API_KEY con un segreto casuale di almeno 32 caratteri.")
    if os.getenv("PUBLIC_BASE_URL") and not os.getenv("PUBLIC_BASE_URL", "").startswith("https://"):
        raise SystemExit("PUBLIC_BASE_URL deve usare HTTPS.")
    app = ArtifactRoutes(BearerAuth(mcp.streamable_http_app(), token))
    uvicorn.run(app, host=os.getenv("MCP_HOST", "0.0.0.0"), port=int(os.getenv("MCP_PORT", "8000")))


if __name__ == "__main__":
    main()
