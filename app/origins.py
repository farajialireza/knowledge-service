"""Origin parsing and WebSocket origin policy."""
import logging
from urllib.parse import urlsplit

from starlette.types import ASGIApp, Receive, Scope, Send

from app.config import Settings

logger = logging.getLogger(__name__)


def _normalize_origin(origin: str) -> str | None:
    """Return a canonical browser origin, or None for invalid values."""
    try:
        parsed = urlsplit(origin.strip())
        port = parsed.port
    except ValueError:
        return None

    if (
        parsed.scheme.lower() not in {"http", "https"}
        or parsed.hostname is None
        or parsed.username is not None
        or parsed.password is not None
        or parsed.path not in {"", "/"}
        or parsed.query
        or parsed.fragment
    ):
        return None

    scheme = parsed.scheme.lower()
    host = parsed.hostname.lower()
    if ":" in host:
        host = f"[{host}]"

    if port is None:
        port = 80 if scheme == "http" else 443
    if (scheme == "http" and port == 80) or (scheme == "https" and port == 443):
        return f"{scheme}://{host}"
    return f"{scheme}://{host}:{port}"


def _configured_origins(settings: Settings) -> list[str]:
    configured = [
        item.strip() for item in settings.allowed_origins.split(",") if item.strip()
    ]
    if settings.environment.lower() == "production" and "*" in configured:
        logger.error("Wildcard WebSocket origins are forbidden in production")
        return []
    return ["*"] if "*" in configured else [
        normalized
        for item in configured
        if (normalized := _normalize_origin(item)) is not None
    ]


def _origin_allowed(origin: str | None, settings: Settings) -> bool:
    configured = [item.strip() for item in settings.allowed_origins.split(",") if item.strip()]
    if settings.environment.lower() == "production" and "*" in configured:
        logger.error("Wildcard WebSocket origins are forbidden in production")
        return False
    normalized = _normalize_origin(origin or "")
    allowed = {_normalize_origin(item) for item in configured}
    return normalized is not None and normalized in allowed


class AllowedOriginWebSocketMiddleware:
    """Reject WebSocket handshakes whose Origin is not configured."""

    def __init__(self, app: ASGIApp, settings: Settings) -> None:
        self.app = app
        self.settings = settings

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "websocket":
            origin = next(
                (
                    value.decode("latin-1")
                    for name, value in scope.get("headers", [])
                    if name.lower() == b"origin"
                ),
                None,
            )
            if not _origin_allowed(origin, self.settings):
                await send({"type": "websocket.close", "code": 1008})
                return

        await self.app(scope, receive, send)
