"""The device as a media player: volume, mute, source and sound profile."""
from __future__ import annotations

from typing import Any

from homeassistant.components.media_player import (
    MediaPlayerDeviceClass,
    MediaPlayerEntity,
    MediaPlayerEntityFeature,
    MediaPlayerState,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import PiSurroundConfigEntry
from .entity import PiSurroundEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(hass: HomeAssistant, entry: PiSurroundConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    async_add_entities([PiSurroundPlayer(entry.runtime_data, "player")])


class PiSurroundPlayer(PiSurroundEntity, MediaPlayerEntity):
    _attr_name = None
    _attr_device_class = MediaPlayerDeviceClass.RECEIVER
    _attr_volume_step = 0.02
    # No play/pause on purpose: that is up to the device sending the sound
    _attr_supported_features = (
        MediaPlayerEntityFeature.VOLUME_SET
        | MediaPlayerEntityFeature.VOLUME_STEP
        | MediaPlayerEntityFeature.VOLUME_MUTE
        | MediaPlayerEntityFeature.SELECT_SOURCE
        | MediaPlayerEntityFeature.SELECT_SOUND_MODE
    )

    @property
    def _cfg(self) -> dict[str, Any]:
        return self.coordinator.data["config"]

    @property
    def _track(self) -> dict[str, str] | None:
        return self.coordinator.data.get("track")

    @property
    def media_artist(self) -> str | None:
        return (self._track or {}).get("artist") or None

    @property
    def media_album_name(self) -> str | None:
        return (self._track or {}).get("album") or None

    @property
    def app_name(self) -> str | None:
        """Where a track comes from."""
        return self.coordinator.sources.get(self.coordinator.data["status"].get("source")) if self._track else None

    @property
    def state(self) -> MediaPlayerState:
        return MediaPlayerState.PLAYING if self.coordinator.data["status"].get("active") else MediaPlayerState.IDLE

    @property
    def volume_level(self) -> float:
        return self._cfg["volume"] / 100

    @property
    def is_volume_muted(self) -> bool:
        return self._cfg["mute"]

    @property
    def source(self) -> str | None:
        return self.coordinator.sources.get(self._cfg["source"])

    @property
    def source_list(self) -> list[str]:
        return list(self.coordinator.sources.values())

    @property
    def sound_mode(self) -> str:
        return self._cfg["profile"]

    @property
    def sound_mode_list(self) -> list[str]:
        return list(self._cfg["profiles"])

    @property
    def media_title(self) -> str | None:
        """The title if the source reports one, otherwise the name of the source that is actually playing."""
        if self._track:
            return self._track["title"]
        return self.coordinator.sources.get(self.coordinator.data["status"].get("source")) if self.state is MediaPlayerState.PLAYING else None

    async def async_set_volume_level(self, volume: float) -> None:
        await self.coordinator.send(volume=round(volume * 100))

    async def async_volume_up(self) -> None:
        await self.coordinator.action("volume_up")

    async def async_volume_down(self) -> None:
        await self.coordinator.action("volume_down")

    async def async_mute_volume(self, mute: bool) -> None:
        await self.coordinator.send(mute=mute)

    async def async_select_source(self, source: str) -> None:
        if source.casefold() == "auto":  # was a source up to version 2, automations may still use it
            await self.coordinator.send(auto_source=True)
        else:
            await self.coordinator.send(source=next((k for k, v in self.coordinator.sources.items() if v == source), source))

    async def async_select_sound_mode(self, sound_mode: str) -> None:
        await self.coordinator.send(profile=sound_mode)
