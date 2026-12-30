"""PiSurround: 5.1 decoder on a Raspberry Pi."""
from __future__ import annotations

from homeassistant.const import CONF_HOST, CONF_PORT, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import PiSurroundClient, PiSurroundError
from .const import CONF_VOICE, DOMAIN
from .coordinator import PiSurroundConfigEntry, PiSurroundCoordinator

PLATFORMS = [Platform.ASSIST_SATELLITE, Platform.BINARY_SENSOR, Platform.MEDIA_PLAYER, Platform.NUMBER, Platform.SELECT, Platform.SENSOR, Platform.SWITCH, Platform.UPDATE]


async def async_setup_entry(hass: HomeAssistant, entry: PiSurroundConfigEntry) -> bool:
    client = PiSurroundClient(async_get_clientsession(hass), entry.data[CONF_HOST], entry.data[CONF_PORT])
    coordinator = PiSurroundCoordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    if not entry.options.get(CONF_VOICE):  # voice was removed
        registry = er.async_get(hass)
        for platform, key in (("assist_satellite", "_voice"), ("select", "-pipeline"), ("select", "-vad_sensitivity")):
            if entity_id := registry.async_get_entity_id(platform, DOMAIN, f"{entry.unique_id}{key}"):
                registry.async_remove(entity_id)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    # ends automatically on unload
    entry.async_create_background_task(hass, coordinator.listen(), "pisurround_listen")
    return True


async def async_unload_entry(hass: HomeAssistant, entry: PiSurroundConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: PiSurroundConfigEntry) -> None:
    """Nobody is left who could listen, so the device closes the microphone."""
    if entry.options.get(CONF_VOICE):
        try:
            await PiSurroundClient(async_get_clientsession(hass), entry.data[CONF_HOST], entry.data[CONF_PORT]).voice("remove")
        except PiSurroundError:
            pass
