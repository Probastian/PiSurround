"""Small client for the Pi's HTTP/WebSocket interface."""
from __future__ import annotations

import asyncio
from typing import Any

import aiohttp
from yarl import URL

MAX_COVER = 3 << 20


class PiSurroundError(Exception):
    """Device unreachable or unusable answer."""


class PiSurroundRejected(PiSurroundError):
    """The device rejected the value."""


class PiSurroundClient:
    def __init__(self, session: aiohttp.ClientSession, host: str, port: int) -> None:
        self.url = URL.build(scheme="http", host=host.strip("[]"), port=port)
        self._session = session

    async def state(self) -> dict[str, Any]:
        """Complete state; also checks that it really is PiSurround answering."""
        try:
            async with self._session.get(self.url / "api/state", timeout=aiohttp.ClientTimeout(total=8)) as r:
                r.raise_for_status()
                data = await r.json()
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as err:
            raise PiSurroundError(str(err) or type(err).__name__) from err
        if not isinstance(data, dict) or not data.get("id") or "config" not in data:
            raise PiSurroundError("Not a PiSurround answer")
        return data

    async def cover(self, cover: str) -> tuple[bytes | None, str | None]:
        """Picture and type. Home Assistant passes both on to the browser, so nothing but pictures gets through."""
        try:
            async with self._session.get(self.url / "api/cover" / cover, timeout=aiohttp.ClientTimeout(total=8), allow_redirects=False) as r:
                if r.status != 200 or r.content_type not in ("image/jpeg", "image/png") or (r.content_length or MAX_COVER + 1) > MAX_COVER:
                    return None, None
                return await r.read(), r.content_type
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError):
            return None, None

    async def set(self, **values: Any) -> None:
        await self._post("api/set", values)

    async def action(self, name: str) -> None:
        await self._post("api/action", {"action": name})

    async def install_update(self, version: str | None) -> None:
        await self._post("api/update", {"op": "install", "version": version})

    async def voice(self, op: str, **values: Any) -> dict[str, Any]:
        """Microphone: pair, check, cancel, remove."""
        return await self._post("api/voice", {"op": op, **values})

    def voice_stream(self, token: str):
        """Sound of the microphone, and the answers back. Only with the token somebody agreed to at the device."""
        return self._session.ws_connect(self.url / "api/voice/stream", headers={"Authorization": f"Bearer {token}"}, heartbeat=20)

    async def _post(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        try:
            async with self._session.post(self.url / path, json=body, timeout=aiohttp.ClientTimeout(total=8)) as r:
                if r.status == 400:
                    raise PiSurroundRejected((await r.json()).get("error", "rejected"))
                r.raise_for_status()
                return await r.json()
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as err:
            raise PiSurroundError(str(err) or type(err).__name__) from err

    def stream(self, kind: str):
        """Takes sound, see control/stream.py. kind: media or announce."""
        return self._session.ws_connect((self.url / "api/stream").with_query(kind=kind), timeout=aiohttp.ClientWSTimeout(ws_close=2))

    def connect(self):
        """The Pi pushes every change through this."""
        return self._session.ws_connect((self.url / "ws").with_query(client="homeassistant"), heartbeat=20)
