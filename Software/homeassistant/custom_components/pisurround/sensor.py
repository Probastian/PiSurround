"""What is coming in right now."""
from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import FORMATS
from .coordinator import PiSurroundConfigEntry
from .entity import PiSurroundEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(hass: HomeAssistant, entry: PiSurroundConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    async_add_entities([FormatSensor(entry.runtime_data, "tv_format")])


class FormatSensor(PiSurroundEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_options = FORMATS

    @property
    def native_value(self) -> str | None:
        value = self.coordinator.data["status"].get("tv_format")
        return value if value in FORMATS else None
