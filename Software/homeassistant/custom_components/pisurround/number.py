"""Levels and tone controls of the active sound profile."""
from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import PiSurroundConfigEntry
from .entity import PiSurroundEntity

PARALLEL_UPDATES = 0
LEVELS = {"center_level": ("FC",), "subwoofer_level": ("LFE",), "rear_level": ("RL", "RR")}
SOUND = {"dialog": (0, 9), "bass": (-10, 10), "treble": (-10, 10)}


async def async_setup_entry(hass: HomeAssistant, entry: PiSurroundConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    async_add_entities(LevelNumber(entry.runtime_data, key, ch) for key, ch in LEVELS.items())
    async_add_entities(SoundNumber(entry.runtime_data, key, *r) for key, r in SOUND.items() if key in entry.runtime_data.profile)


class LevelNumber(PiSurroundEntity, NumberEntity):
    _attr_entity_category = EntityCategory.CONFIG
    _attr_mode = NumberMode.SLIDER
    _attr_native_unit_of_measurement = "dB"
    _attr_native_min_value = -12
    _attr_native_max_value = 12
    _attr_native_step = 0.5

    def __init__(self, coordinator, key: str, channels: tuple[str, ...]) -> None:
        super().__init__(coordinator, key)
        self._channels = channels

    @property
    def native_value(self) -> float:
        gains = self.coordinator.profile["gains"]
        return sum(gains[c] for c in self._channels) / len(self._channels)

    async def async_set_native_value(self, value: float) -> None:
        await self.coordinator.send(sound={"gains": {c: value for c in self._channels}})


class SoundNumber(PiSurroundEntity, NumberEntity):
    _attr_entity_category = EntityCategory.CONFIG
    _attr_mode = NumberMode.SLIDER
    _attr_native_unit_of_measurement = "dB"
    _attr_native_step = 1

    def __init__(self, coordinator, key: str, low: float, high: float) -> None:
        super().__init__(coordinator, key)
        self._key, self._attr_native_min_value, self._attr_native_max_value = key, low, high

    @property
    def native_value(self) -> float:
        return self.coordinator.profile[self._key]

    async def async_set_native_value(self, value: float) -> None:
        await self.coordinator.send(sound={self._key: value})
