"""Setup through the user interface."""
from __future__ import annotations

import asyncio
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlowWithReload
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo

from .api import PiSurroundClient, PiSurroundError, PiSurroundRejected
from .const import CONF_VOICE, DEFAULT_PORT, DOMAIN


class PiSurroundConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self) -> None:
        self._found: dict[str, Any] = {}
        self._name = "PiSurround"

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> PiSurroundOptionsFlow:
        return PiSurroundOptionsFlow()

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
        self._abort_if_unique_id_configured(updates=self._found)      # pick up a new IP
        self._name = state["config"]["name"]
        self.context["title_placeholders"] = {"name": self._name}
        return await self.async_step_confirm()

    async def async_step_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(title=self._name, data=self._found)
        self._set_confirm_only()
        return self.async_show_form(step_id="confirm", description_placeholders={"name": self._name, "host": self._found[CONF_HOST]})


class PiSurroundOptionsFlow(OptionsFlowWithReload):
    """Voice. Whoever opens this gets a token, and it counts once somebody at the device agrees to the same number that is shown here."""

    def __init__(self) -> None:
        self._token = ""
        self._code = ""
        self._task: asyncio.Task[bool] | None = None

    @property
    def _client(self) -> PiSurroundClient:
        data = self.config_entry.data
        return PiSurroundClient(async_get_clientsession(self.hass), data[CONF_HOST], data[CONF_PORT])

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if self.config_entry.options.get(CONF_VOICE):
            return self.async_show_menu(step_id="init", menu_options=["voice", "remove"])
        return await self.async_step_voice()

    async def async_step_voice(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is None:
            return self.async_show_form(step_id="voice")
        try:
            if "voice" not in await self._client.state():
                return self.async_abort(reason="too_old")
            answer = await self._client.voice("pair")
        except PiSurroundRejected as err:
            return self.async_abort(reason="rejected", description_placeholders={"error": str(err)})
        except PiSurroundError:
            return self.async_abort(reason="cannot_connect")
        self._token, self._code = answer["token"], answer.get("confirm", "")
        self._task = self.hass.async_create_task(self._agreed())
        return await self.async_step_wait()

    async def _agreed(self) -> bool:
        while True:
            try:
                answer = await self._client.voice("check", token=self._token)
            except PiSurroundError:
                return False
            if answer["valid"] or not answer["asking"]:
                return answer["valid"]
            await asyncio.sleep(1)

    async def async_step_wait(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if not self._task.done():
            return self.async_show_progress(step_id="wait", progress_action="wait", description_placeholders={"code": self._code}, progress_task=self._task)
        return self.async_show_progress_done(next_step_id="done" if self._task.result() else "declined")

    async def async_step_done(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return self.async_create_entry(data={**self.config_entry.options, CONF_VOICE: self._token})

    async def async_step_declined(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return self.async_abort(reason="declined")

    async def async_step_remove(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        try:
            await self._client.voice("remove")
        except PiSurroundError:
            return self.async_abort(reason="cannot_connect")
        return self.async_create_entry(data={k: v for k, v in self.config_entry.options.items() if k != CONF_VOICE})

    @callback
    def async_remove(self) -> None:
        if self._task:
            self._task.cancel()
