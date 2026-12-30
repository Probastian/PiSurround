"""Stereo distribution and night mode."""
from homeassistant.components.assist_pipeline import AssistPipelineSelect, VadSensitivitySelect
from homeassistant.components.select import SelectEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import CONF_VOICE, DOMAIN
from .coordinator import PiSurroundConfigEntry
from .entity import PiSurroundEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(hass: HomeAssistant, entry: PiSurroundConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    async_add_entities([UpmixSelect(entry.runtime_data, "upmix")])
    if "night" in entry.runtime_data.profile:
        async_add_entities([NightSelect(entry.runtime_data, "night")])
    if entry.options.get(CONF_VOICE):
        async_add_entities([AssistantSelect(hass, entry), PauseSelect(hass, entry)])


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


class AssistantSelect(AssistPipelineSelect):
    """Which assistant answers."""
    _attr_has_entity_name = True

    def __init__(self, hass: HomeAssistant, entry: PiSurroundConfigEntry) -> None:
        super().__init__(hass, DOMAIN, entry.unique_id)
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, entry.unique_id)})


class PauseSelect(VadSensitivitySelect):
    """How long a pause ends the question."""
    _attr_has_entity_name = True

    def __init__(self, hass: HomeAssistant, entry: PiSurroundConfigEntry) -> None:
        super().__init__(hass, entry.unique_id)
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, entry.unique_id)})
