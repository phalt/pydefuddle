"""The network interface that the async extractors use."""

from __future__ import annotations

import json
from collections.abc import Awaitable, Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx


@dataclass
class Response:
    status: int
    text: str = ""
    # The URL after redirects.
    url: str = ""
    headers: Mapping[str, str] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return 200 <= self.status < 300

    def json(self) -> Any:
        return json.loads(self.text)


class Fetch(Protocol):
    """``DefuddleOptions.fetch``. Replace it to add cookies, a proxy or a cache."""

    def __call__(
        self,
        url: str,
        *,
        method: str = "GET",
        headers: Mapping[str, str] | None = None,
        body: str | None = None,
        timeout: float | None = None,
    ) -> Awaitable[Response]: ...


async def fetch(
    url: str,
    *,
    method: str = "GET",
    headers: Mapping[str, str] | None = None,
    body: str | None = None,
    timeout: float | None = None,
) -> Response:
    async with httpx.AsyncClient(follow_redirects=True, timeout=timeout) as client:
        response = await client.request(method, url, headers=headers, content=body)
        return Response(response.status_code, response.text, str(response.url), response.headers)
