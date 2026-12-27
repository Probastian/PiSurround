"""Update of the device. Only does something once updates are allowed on the device itself."""
from __future__ import annotations

from typing import Any

from homeassistant.components.update import UpdateDeviceClass, UpdateEntity, UpdateEntityFeature
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import PiSurroundConfigEntry
from .entity import PiSurroundEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(hass: HomeAssistant, entry: PiSurroundConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    if entry.runtime_data.data.get("update", {}).get("managed"):
        async_add_entities([DeviceUpdate(entry.runtime_data, "update")])


class DeviceUpdate(PiSurroundEntity, UpdateEntity):
    _attr_device_class = UpdateDeviceClass.FIRMWARE
    _attr_entity_category = EntityCategory.CONFIG

    @property
    def _state(self) -> dict[str, Any]:
        return self.coordinator.data.get("update", {})

    @property
    def available(self) -> bool:
        return self.coordinator.last_update_success and self._state.get("managed", False)

    @property
    def supported_features(self) -> UpdateEntityFeature:
        """Without permission on the device there is no install button."""
        if not self._state.get("enabled"):
            return UpdateEntityFeature(0)
        return UpdateEntityFeature.INSTALL | UpdateEntityFeature.PROGRESS | UpdateEntityFeature.RELEASE_NOTES

    @property
    def installed_version(self) -> str | None:
        return self._state.get("version")

    @property
    def latest_version(self) -> str | None:
        """Unknown as long as the device isn't allowed to look."""
        if not self._state.get("enabled"):
            return None
        return (self._state.get("offer") or {}).get("version") or self.installed_version

    @property
    def in_progress(self) -> bool:
        return self._state.get("phase") in ("installing", "ready", "restarting")

    @property
    def update_percentage(self) -> int | None:
        return self._state.get("percent") if self._state.get("phase") == "installing" else None

    @property
    def release_url(self) -> str | None:
        repo = self._state.get("repo")
        return f"https://github.com/{repo}/releases" if repo else None

    async def async_release_notes(self) -> str | None:
        return (self._state.get("offer") or {}).get("notes")

    async def async_install(self, version: str | None, backup: bool, **kwargs: Any) -> None:
        await self.coordinator.install_update(self.latest_version)
