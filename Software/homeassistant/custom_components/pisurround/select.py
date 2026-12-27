"""Stereo distribution and night mode."""
from homeassistant.components.select import SelectEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import PiSurroundConfigEntry
from .entity import PiSurroundEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(hass: HomeAssistant, entry: PiSurroundConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    async_add_entities([UpmixSelect(entry.runtime_data, "upmix")])
    if "night" in entry.runtime_data.profile:
        async_add_entities([NightSelect(entry.runtime_data, "night")])


class UpmixSelect(PiSurroundEntity, SelectEntity):
    _attr_entity_category = EntityCategory.CONFIG
    _attr_options = ["stereo", "matrix", "all"]

    @property
    def current_option(self) -> str:
        return self.coordinator.profile["upmix"]

    async def async_select_option(self, option: str) -> None:
        await self.coordinator.send(sound={"upmix": option})


class NightSelect(PiSurroundEntity, SelectEntity):
    """Quiet parts louder, loud parts quieter."""
    _attr_options = ["off", "low", "medium", "high"]

    @property
    def current_option(self) -> str:
        return self.options[self.coordinator.profile["night"]]

    async def async_select_option(self, option: str) -> None:
        await self.coordinator.send(sound={"night": self.options.index(option)})
