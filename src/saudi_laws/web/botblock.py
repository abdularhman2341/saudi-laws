"""Stops crawlers that the site does not serve while it is in trial.

Blocked: OpenAI's training crawler (GPTBot) and two Google Cloud addresses that crawl
the site behind a browser user agent. Both get a 403 with a short notice that the site
is in trial. /robots.txt stays open so crawlers can read the Disallow rule.
Search crawlers (Googlebot, Bingbot, OAI-SearchBot) and people are not affected.
"""

from __future__ import annotations

from starlette.responses import PlainTextResponse

BLOCKED_AGENTS = ("gptbot",)
BLOCKED_IPS = frozenset({"35.206.120.133", "35.209.90.187"})

NOTICE = (
    "هذا الموقع تحت التجربة، والزحف الآلي عليه موقوف حاليًا.\n"
    "This site is in a trial period. Automated crawling is not allowed at this time.\n"
)

_IP_HEADERS = (b"cf-connecting-ip", b"x-real-ip", b"x-forwarded-for")


def _ips(scope) -> set[str]:
    headers = dict(scope.get("headers") or [])
    found = set()
    for name in _IP_HEADERS:
        value = headers.get(name)
        if value:
            found.update(part.strip() for part in value.decode("latin-1").split(","))
    client = scope.get("client")
    if client:
        found.add(client[0])
    return found


def is_blocked(scope) -> bool:
    headers = dict(scope.get("headers") or [])
    agent = (headers.get(b"user-agent") or b"").decode("latin-1").lower()
    if any(name in agent for name in BLOCKED_AGENTS):
        return True
    return not BLOCKED_IPS.isdisjoint(_ips(scope))


class BotBlockMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["path"] in ("/robots.txt", "/healthz") or not is_blocked(scope):
            return await self.app(scope, receive, send)
        resp = PlainTextResponse(NOTICE, status_code=403, headers={
            "Cache-Control": "no-store", "X-Robots-Tag": "noindex"})
        return await resp(scope, receive, send)
