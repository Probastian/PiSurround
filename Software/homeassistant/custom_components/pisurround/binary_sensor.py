"""Meldet, wenn die Soundkarte fehlt."""
from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import PiSurroundConfigEntry
from .entity import PiSurroundEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(hass: HomeAssistant, entry: PiSurroundConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    async_add_entities([SoundCardProblem(entry.runtime_data, "sound_card")])


class SoundCardProblem(PiSurroundEntity, BinarySensorEntity):
    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def is_on(self) -> bool:
        return not self.coordinator.data["status"].get("out_open", False)
