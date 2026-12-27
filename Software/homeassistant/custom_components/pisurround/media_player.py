"""Der Verstärker als Media-Player: Lautstärke, Stumm, Quelle und Klangprofil."""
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

from .const import SOURCES
from .coordinator import PiSurroundConfigEntry
from .entity import PiSurroundEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(hass: HomeAssistant, entry: PiSurroundConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    async_add_entities([PiSurroundPlayer(entry.runtime_data, "player")])


class PiSurroundPlayer(PiSurroundEntity, MediaPlayerEntity):
    _attr_name = None
    _attr_device_class = MediaPlayerDeviceClass.RECEIVER
    _attr_source_list = list(SOURCES.values())
    _attr_volume_step = 0.02
    # Start/Pause gibt es bewusst nicht: das steuert das Gerät, das den Ton schickt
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
        """Bei "Auto" sieht man so auch neben einem Titel, woher er kommt."""
        return SOURCES.get(self.coordinator.data["status"].get("source")) if self._track else None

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
        return SOURCES.get(self._cfg["source"])

    @property
    def sound_mode(self) -> str:
        return self._cfg["profile"]

    @property
    def sound_mode_list(self) -> list[str]:
        return list(self._cfg["profiles"])

    @property
    def media_title(self) -> str | None:
        """Titel, falls die Quelle einen meldet. Sonst der Name der Quelle, die tatsächlich spielt."""
        if self._track:
            return self._track["title"]
        return SOURCES.get(self.coordinator.data["status"].get("source")) if self.state is MediaPlayerState.PLAYING else None

    async def async_set_volume_level(self, volume: float) -> None:
        await self.coordinator.send(volume=round(volume * 100))

    async def async_volume_up(self) -> None:
        await self.coordinator.action("volume_up")

    async def async_volume_down(self) -> None:
        await self.coordinator.action("volume_down")

    async def async_mute_volume(self, mute: bool) -> None:
        await self.coordinator.send(mute=mute)

    async def async_select_source(self, source: str) -> None:
        await self.coordinator.send(source=next((k for k, v in SOURCES.items() if v == source), source))

    async def async_select_sound_mode(self, sound_mode: str) -> None:
        await self.coordinator.send(profile=sound_mode)
