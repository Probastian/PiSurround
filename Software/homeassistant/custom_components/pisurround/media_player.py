"""The device as a media player: volume, mute, source, sound profile, and media from Home Assistant."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components import media_source
from homeassistant.components.media_player import (
    ATTR_MEDIA_ANNOUNCE,
    ATTR_MEDIA_EXTRA,
    BrowseMedia,
    MediaPlayerDeviceClass,
    MediaPlayerEntity,
    MediaPlayerEntityFeature,
    MediaPlayerState,
    MediaType,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import SOURCES
from .coordinator import PiSurroundConfigEntry, PiSurroundCoordinator
from .entity import PiSurroundEntity
from .stream import Player, Stream, async_find

PARALLEL_UPDATES = 0


async def async_setup_entry(hass: HomeAssistant, entry: PiSurroundConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    async_add_entities([PiSurroundPlayer(entry.runtime_data, "player")])


class PiSurroundPlayer(PiSurroundEntity, MediaPlayerEntity):
    _attr_name = None
    _attr_device_class = MediaPlayerDeviceClass.RECEIVER
    _attr_volume_step = 0.02
    _base = (
        MediaPlayerEntityFeature.VOLUME_SET
        | MediaPlayerEntityFeature.VOLUME_STEP
        | MediaPlayerEntityFeature.VOLUME_MUTE
        | MediaPlayerEntityFeature.SELECT_SOURCE
        | MediaPlayerEntityFeature.SELECT_SOUND_MODE
    )
    _media = MediaPlayerEntityFeature.PLAY_MEDIA | MediaPlayerEntityFeature.BROWSE_MEDIA | MediaPlayerEntityFeature.MEDIA_ANNOUNCE
    _control = MediaPlayerEntityFeature.PLAY | MediaPlayerEntityFeature.PAUSE | MediaPlayerEntityFeature.STOP

    def __init__(self, coordinator: PiSurroundCoordinator, key: str) -> None:
        super().__init__(coordinator, key)
        self._player = Player(coordinator.hass, coordinator.config_entry, coordinator.client, self.async_write_ha_state)

    async def async_will_remove_from_hass(self) -> None:
        await self._player.stop()
        await super().async_will_remove_from_hass()

    @property
    def supported_features(self) -> MediaPlayerEntityFeature:
        """Play and pause only for what Home Assistant plays itself: everything else is up to the device sending the sound."""
        result = self._base
        if "streams" in self.coordinator.data:  # not in older versions of the device
            result |= self._media
        if self._own:
            result |= self._control
        elif self._player.announcing:
            result |= MediaPlayerEntityFeature.STOP
        return result

    @property
    def _own(self) -> Stream | None:
        """What Home Assistant plays, unless another source is heard."""
        status = self.coordinator.data["status"]
        return self._player.media if status.get("source") == "media" or not status.get("active") else None

    @property
    def _cfg(self) -> dict[str, Any]:
        return self.coordinator.data["config"]

    @property
    def _track(self) -> dict[str, str] | None:
        if self._own:  # the device reports it a moment later, and forgets it in a pause
            return self._own.track if self._own.track["title"] else None
        return self.coordinator.data.get("track")

    @property
    def media_artist(self) -> str | None:
        return (self._track or {}).get("artist") or None

    @property
    def media_album_name(self) -> str | None:
        return (self._track or {}).get("album") or None

    @property
    def media_image_hash(self) -> str | None:
        """The device names a cover by the hash of its contents. With it, Home Assistant offers the picture under its own address."""
        return (self._track or {}).get("cover") or super().media_image_hash  # or the thumbnail of what Home Assistant plays

    async def async_get_media_image(self) -> tuple[bytes | None, str | None]:
        return await self.coordinator.client.cover(cover) if (cover := (self._track or {}).get("cover")) else await super().async_get_media_image()

    @property
    def app_name(self) -> str | None:
        """Where a track comes from."""
        if self._own:
            return SOURCES["media"]
        return self.coordinator.sources.get(self.coordinator.data["status"].get("source")) if self._track else None

    @property
    def state(self) -> MediaPlayerState:
        if self._own:
            return MediaPlayerState.PAUSED if self._player.paused else MediaPlayerState.PLAYING if self._own.begun.is_set() else MediaPlayerState.BUFFERING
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

    @property
    def media_content_type(self) -> MediaType | None:
        return MediaType.MUSIC if self._own else None

    @property
    def media_duration(self) -> float | None:
        return self._own.duration if self._own else None

    @property
    def media_position(self) -> float | None:
        return self._own.media.start if self._own and self._own.duration else None

    @property
    def media_position_updated_at(self) -> datetime | None:
        return self._own.position_at if self._own and self._own.duration else None

    @property
    def media_image_url(self) -> str | None:
        return self._own.media.image if self._own else None

    async def async_browse_media(self, media_content_type: MediaType | str | None = None, media_content_id: str | None = None) -> BrowseMedia:
        return await media_source.async_browse_media(self.hass, media_content_id, content_filter=lambda item: item.media_content_type.startswith("audio/"))

    async def async_play_media(self, media_type: MediaType | str, media_id: str, **kwargs: Any) -> None:
        """Returns when it can be heard. An announcement returns when it is over, so that a script can go on after it."""
        with self.coordinator.errors():
            media = await async_find(self.hass, self.entity_id, media_id, kwargs.get(ATTR_MEDIA_EXTRA) or {})
            await self._player.play("announce" if kwargs.get(ATTR_MEDIA_ANNOUNCE) else "media", media)

    async def async_media_play(self) -> None:
        with self.coordinator.errors():
            await self._player.resume()

    async def async_media_pause(self) -> None:
        await self._player.pause()

    async def async_media_stop(self) -> None:
        await self._player.stop()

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
