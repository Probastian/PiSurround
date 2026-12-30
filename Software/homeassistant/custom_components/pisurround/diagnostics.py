"""Diagnostics download without credentials and address."""
from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from .coordinator import PiSurroundConfigEntry


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: PiSurroundConfigEntry) -> dict:
    return {"connected": entry.runtime_data.last_update_success, "state": async_redact_data(entry.runtime_data.data, {"id", "mqtt", "bluetooth", "source", "sources", "voice"})}
