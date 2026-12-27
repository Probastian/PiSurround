"""Hält die Verbindung zum Pi und verteilt seine Meldungen."""
from __future__ import annotations

import asyncio
from typing import Any

import aiohttp

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import PiSurroundClient, PiSurroundError, PiSurroundRejected
from .const import DOMAIN, LOGGER

type PiSurroundConfigEntry = ConfigEntry[PiSurroundCoordinator]


class PiSurroundCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    config_entry: PiSurroundConfigEntry
    retry_min = 2
    retry_max = 60

    def __init__(self, hass: HomeAssistant, entry: PiSurroundConfigEntry, client: PiSurroundClient) -> None:
        super().__init__(hass, LOGGER, config_entry=entry, name=DOMAIN)
        self.client = client

    async def _async_update_data(self) -> dict[str, Any]:
        try:
            data = await self.client.state()
        except PiSurroundError as err:
            raise UpdateFailed(str(err)) from err
        if data["id"] != self.config_entry.unique_id:
            raise UpdateFailed("Unter dieser Adresse antwortet ein anderes PiSurround-Gerät")
        return data

    async def listen(self) -> None:
        """Läuft, solange der Eintrag geladen ist; verbindet nach Ausfällen neu."""
        wait = self.retry_min
        while True:
            reason = "Verbindung getrennt"
            try:
                async with self.client.connect() as ws:
                    async for msg in ws:
                        if msg.type is not aiohttp.WSMsgType.TEXT:
                            continue
                        data = msg.json()
                        if data.get("id") != self.config_entry.unique_id:
                            reason = "Anderes Gerät unter dieser Adresse"
                            break
                        wait = self.retry_min
                        self.async_set_updated_data(data)
            except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as err:
                reason = str(err) or type(err).__name__
            self.async_set_update_error(PiSurroundError(reason))
            await asyncio.sleep(wait)
            wait = min(wait * 2, self.retry_max)

    async def send(self, **values: Any) -> None:
        await self._run(self.client.set(**values))

    async def action(self, name: str) -> None:
        await self._run(self.client.action(name))

    async def _run(self, call) -> None:
        try:
            await call
        except PiSurroundRejected as err:
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="rejected", translation_placeholders={"error": str(err)}) from err
        except PiSurroundError as err:
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="unreachable", translation_placeholders={"error": str(err)}) from err

    @property
    def profile(self) -> dict[str, Any]:
        cfg = self.data["config"]
        return cfg["profiles"][cfg["profile"]]
