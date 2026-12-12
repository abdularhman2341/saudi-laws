"""Per-device request limit (no accounts): a token bucket per client IP, kept in memory.

Behind Cloudflare the client IP is CF-Connecting-IP. Limits (requests per minute, burst):
pages 120, MCP 60, form posts 6 per 10 minutes.
"""

from __future__ import annotations

import time

from starlette.responses import JSONResponse, PlainTextResponse

LIMITS = {  # bucket: (capacity, refill per second)
    "page": (120, 2.0),
    "mcp": (60, 1.0),
    "post": (6, 0.01),
}


class RateLimitMiddleware:
    def __init__(self, app):
        self.app = app
        self.buckets: dict[tuple[str, str], tuple[float, float]] = {}
        self.last_sweep = time.monotonic()

    def _ip(self, scope) -> str:
        headers = dict(scope.get("headers") or [])
        ip = headers.get(b"cf-connecting-ip") or headers.get(b"x-real-ip")
        if ip:
            return ip.decode()
        return (scope.get("client") or ("?", 0))[0]

    def _take(self, key: tuple[str, str], cap: int, rate: float) -> bool:
        now = time.monotonic()
        tokens, ts = self.buckets.get(key, (float(cap), now))
        tokens = min(cap, tokens + (now - ts) * rate)
        if tokens < 1:
            self.buckets[key] = (tokens, now)
            return False
        self.buckets[key] = (tokens - 1, now)
        if now - self.last_sweep > 600:
            self.buckets = {k: v for k, v in self.buckets.items() if now - v[1] < 600}
            self.last_sweep = now
        return True

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["path"].startswith("/static/") or scope["path"] == "/healthz":
            return await self.app(scope, receive, send)
        path, method = scope["path"], scope["method"]
        if path.startswith("/mcp"):
            bucket = "mcp"
        elif method == "POST" and path not in ("/admin/inbox/status", "/admin/inbox/logout"):
            bucket = "post"
        else:
            bucket = "page"
        cap, rate = LIMITS[bucket]
        if not self._take((self._ip(scope), bucket), cap, rate):
            if bucket == "mcp":
                resp = JSONResponse({"error": "rate limited: too many requests from this device, retry in a minute"},
                                    status_code=429, headers={"Retry-After": "60"})
            else:
                resp = PlainTextResponse("طلبات كثيرة من هذا الجهاز في وقت قصير. حاول بعد دقيقة.", status_code=429,
                                         headers={"Retry-After": "60"})
            return await resp(scope, receive, send)
        return await self.app(scope, receive, send)
