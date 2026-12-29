"""Automatic switching to the source that is playing."""
from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import PiSurroundConfigEntry
from .entity import PiSurroundEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(hass: HomeAssistant, entry: PiSurroundConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    if "auto_source" in entry.runtime_data.data["config"]:
        async_add_entities([AutoSourceSwitch(entry.runtime_data, "auto_source")])


class AutoSourceSwitch(PiSurroundEntity, SwitchEntity):
    """Turning it on also releases a source that was picked by hand."""
    _attr_entity_category = EntityCategory.CONFIG

    @property
    def is_on(self) -> bool:
        return self.coordinator.data["config"]["auto_source"]

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.coordinator.send(auto_source=True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.send(auto_source=False)
