"""Gemeinsame Grundlage."""
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import PiSurroundCoordinator


class PiSurroundEntity(CoordinatorEntity[PiSurroundCoordinator]):
    _attr_has_entity_name = True

    def __init__(self, coordinator: PiSurroundCoordinator, key: str) -> None:
        super().__init__(coordinator)
        uid = coordinator.config_entry.unique_id
        self._attr_unique_id = f"{uid}_{key}"
        self._attr_translation_key = key
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, uid)},
            name=coordinator.data["config"]["name"],
            manufacturer="PiSurround",
            model="5.1-Decoder",
            sw_version=coordinator.data.get("version"),
            configuration_url=str(coordinator.client.url),
        )

    @property
    def available(self) -> bool:
        # "online" = die Audio-Engine auf dem Pi läuft
        return super().available and self.coordinator.data["online"]
