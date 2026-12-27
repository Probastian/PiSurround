"""Kleiner Client für die HTTP-/WebSocket-Schnittstelle des Pi."""
from __future__ import annotations

import asyncio
from typing import Any

import aiohttp
from yarl import URL


class PiSurroundError(Exception):
    """Gerät nicht erreichbar oder Antwort unbrauchbar."""


class PiSurroundRejected(PiSurroundError):
    """Gerät hat den Wert abgelehnt."""


class PiSurroundClient:
    def __init__(self, session: aiohttp.ClientSession, host: str, port: int) -> None:
        self.url = URL.build(scheme="http", host=host.strip("[]"), port=port)
        self._session = session

    async def state(self) -> dict[str, Any]:
        """Kompletter Zustand; prüft zugleich, ob dort wirklich PiSurround antwortet."""
        try:
            async with self._session.get(self.url / "api/state", timeout=aiohttp.ClientTimeout(total=8)) as r:
                r.raise_for_status()
                data = await r.json()
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as err:
            raise PiSurroundError(str(err) or type(err).__name__) from err
        if not isinstance(data, dict) or not data.get("id") or "config" not in data:
            raise PiSurroundError("Keine PiSurround-Antwort")
        return data

    async def set(self, **values: Any) -> None:
        await self._post("api/set", values)

    async def action(self, name: str) -> None:
        await self._post("api/action", {"action": name})

    async def _post(self, path: str, body: dict[str, Any]) -> None:
        try:
            async with self._session.post(self.url / path, json=body, timeout=aiohttp.ClientTimeout(total=8)) as r:
                if r.status == 400:
                    raise PiSurroundRejected((await r.json()).get("error", "abgelehnt"))
                r.raise_for_status()
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as err:
            raise PiSurroundError(str(err) or type(err).__name__) from err

    def connect(self):
        """Der Pi schickt hierüber jede Änderung von selbst."""
        return self._session.ws_connect((self.url / "ws").with_query(client="homeassistant"), heartbeat=20)
