"""Einrichtung über die Oberfläche."""
from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo

from .api import PiSurroundClient, PiSurroundError
from .const import DEFAULT_PORT, DOMAIN


class PiSurroundConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self) -> None:
        self._found: dict[str, Any] = {}
        self._name = "PiSurround"

    async def _probe(self, host: str, port: int) -> dict[str, Any]:
        return await PiSurroundClient(async_get_clientsession(self.hass), host, port).state()

    async def _form(self, step: str, user_input: dict[str, Any] | None, default: dict[str, Any]) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            default = user_input = {CONF_HOST: user_input[CONF_HOST].strip(), CONF_PORT: user_input[CONF_PORT]}
            try:
                state = await self._probe(user_input[CONF_HOST], user_input[CONF_PORT])
            except (PiSurroundError, ValueError):
                errors["base"] = "cannot_connect"
            else:
                await self.async_set_unique_id(state["id"])
                if step == "reconfigure":
                    self._abort_if_unique_id_mismatch(reason="wrong_device")
                    return self.async_update_reload_and_abort(self._get_reconfigure_entry(), data_updates=user_input)
                self._abort_if_unique_id_configured(updates=user_input)
                return self.async_create_entry(title=state["config"]["name"], data=user_input)
        return self.async_show_form(
            step_id=step,
            data_schema=vol.Schema({
                vol.Required(CONF_HOST, default=default.get(CONF_HOST, vol.UNDEFINED)): str,
                vol.Required(CONF_PORT, default=default.get(CONF_PORT, DEFAULT_PORT)): vol.All(vol.Coerce(int), vol.Range(1, 65535)),
            }),
            errors=errors,
        )

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._form("user", user_input, {})

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._form("reconfigure", user_input, dict(self._get_reconfigure_entry().data))

    async def async_step_zeroconf(self, discovery_info: ZeroconfServiceInfo) -> ConfigFlowResult:
        self._found = {CONF_HOST: discovery_info.host, CONF_PORT: discovery_info.port or DEFAULT_PORT}
        try:
            state = await self._probe(**self._found)
        except (PiSurroundError, ValueError):
            return self.async_abort(reason="cannot_connect")
        await self.async_set_unique_id(state["id"])
        self._abort_if_unique_id_configured(updates=self._found)      # neue IP übernehmen
        self._name = state["config"]["name"]
        self.context["title_placeholders"] = {"name": self._name}
        return await self.async_step_confirm()

    async def async_step_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(title=self._name, data=self._found)
        self._set_confirm_only()
        return self.async_show_form(step_id="confirm", description_placeholders={"name": self._name, "host": self._found[CONF_HOST]})
