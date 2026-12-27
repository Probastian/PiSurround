"""Keeps the connection to the Pi and distributes its messages."""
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
            raise UpdateFailed("A different PiSurround device answers at this address")
        return data

    async def listen(self) -> None:
        """Runs while the entry is loaded; reconnects after failures."""
        wait = self.retry_min
        while True:
            reason = "Connection closed"
            try:
                async with self.client.connect() as ws:
                    async for msg in ws:
                        if msg.type is not aiohttp.WSMsgType.TEXT:
                            continue
                        data = msg.json()
                        if data.get("id") != self.config_entry.unique_id:
                            reason = "Different device at this address"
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

    async def install_update(self, version: str | None) -> None:
        await self._run(self.client.install_update(version))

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
