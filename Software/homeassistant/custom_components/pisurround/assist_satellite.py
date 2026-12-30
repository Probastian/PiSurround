"""Voice: Home Assistant listens through the microphone of the device and answers through its speakers. Only there once somebody agreed at the device."""
from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator
import contextlib
from typing import Any

import aiohttp

from homeassistant.components import ffmpeg, tts
from homeassistant.components.assist_pipeline import PipelineEvent, PipelineEventType, PipelineStage
from homeassistant.components.assist_satellite import (
    AssistSatelliteAnnouncement,
    AssistSatelliteConfiguration,
    AssistSatelliteEntity,
    AssistSatelliteEntityFeature,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import CONF_VOICE, DOMAIN, LOGGER
from .coordinator import PiSurroundConfigEntry, PiSurroundCoordinator
from .entity import PiSurroundEntity

PARALLEL_UPDATES = 0
QUEUE = 100  # chunks of 100 ms that may wait for the pipeline
HARMLESS = {"stt-no-text-recognized", "duplicate_wake_up_detected", "wake-word-timeout"}


async def async_setup_entry(hass: HomeAssistant, entry: PiSurroundConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    if token := entry.options.get(CONF_VOICE):
        async_add_entities([PiSurroundSatellite(entry.runtime_data, token)])


class PiSurroundSatellite(PiSurroundEntity, AssistSatelliteEntity):
    _attr_supported_features = AssistSatelliteEntityFeature.ANNOUNCE | AssistSatelliteEntityFeature.START_CONVERSATION
    # The device has no decoder
    _attr_tts_options = {tts.ATTR_PREFERRED_FORMAT: "wav", tts.ATTR_PREFERRED_SAMPLE_RATE: 48000, tts.ATTR_PREFERRED_SAMPLE_CHANNELS: 2, tts.ATTR_PREFERRED_SAMPLE_BYTES: 2}
    pause = 30  # seconds after a problem with the assistant

    def __init__(self, coordinator: PiSurroundCoordinator, token: str) -> None:
        super().__init__(coordinator, "voice")
        self._token = token
        self._ws: aiohttp.ClientWebSocketResponse | None = None
        self._audio: asyncio.Queue[bytes] = asyncio.Queue(QUEUE)
        self._free = asyncio.Event()  # not set while an announcement is made
        self._free.set()
        self._played = asyncio.Event()
        self._speaking = asyncio.Lock()
        self._listen_next = False  # the next question needs no wake word
        self._woken = False
        self._problem: str | None = None
        self._tts: str | None = None
        self._answer: asyncio.Task | None = None

    @property
    def available(self) -> bool:
        return super().available and self._ws is not None

    def _select(self, key: str) -> str | None:
        return er.async_get(self.hass).async_get_entity_id("select", DOMAIN, f"{self.coordinator.config_entry.unique_id}-{key}")

    @property
    def pipeline_entity_id(self) -> str | None:
        return self._select("pipeline")

    @property
    def vad_sensitivity_entity_id(self) -> str | None:
        return self._select("vad_sensitivity")

    @callback
    def async_get_configuration(self) -> AssistSatelliteConfiguration:
        """The wake word is found by the pipeline, so there is nothing to choose here."""
        raise NotImplementedError

    async def async_set_configuration(self, config: AssistSatelliteConfiguration) -> None:
        raise NotImplementedError

    # --- Connection ---------------------------------------------------------
    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(self._background(self._run(), "connection").cancel)

    def _background(self, job, name: str) -> asyncio.Task:
        return self.coordinator.config_entry.async_create_background_task(self.hass, job, f"pisurround_voice_{name}")

    async def _run(self) -> None:
        refused = False
        while True:
            wait = 5
            try:
                async with self.coordinator.client.voice_stream(self._token) as ws:
                    refused = False
                    await self._serve(ws)
            except aiohttp.WSServerHandshakeError as err:
                if err.status == 401:
                    wait = 60
                    if not refused:
                        LOGGER.warning("The device doesn't let Home Assistant listen any more. Set up voice again: PiSurround, Configure")
                    refused = True
            except (aiohttp.ClientError, TimeoutError, OSError):
                pass
            await asyncio.sleep(wait)

    async def _serve(self, ws: aiohttp.ClientWebSocketResponse) -> None:
        self._ws = ws
        self.async_write_ha_state()
        job = self._background(self._pipelines(), "pipelines")
        try:
            async for msg in ws:
                if msg.type is aiohttp.WSMsgType.BINARY:
                    if self._audio.full():
                        self._audio.get_nowait()
                    self._audio.put_nowait(msg.data)
                elif msg.type is aiohttp.WSMsgType.TEXT and msg.json().get("played"):
                    self._played.set()
        finally:
            self._ws = None
            self._played.set()
            for task in (job, self._answer):
                if task:
                    task.cancel()
            await self._cancel_running_pipeline()
            self._answer = None
            self.tts_response_finished()

    async def _tell(self, **message: Any) -> None:
        if self._ws is not None:
            with contextlib.suppress(aiohttp.ClientError, ConnectionError, RuntimeError):
                await self._ws.send_json(message)

    # --- Questions ------------------------------------------------------------
    async def _chunks(self) -> AsyncGenerator[bytes]:
        while True:
            yield await self._audio.get()

    async def _pipelines(self) -> None:
        """One pipeline after the other: wake word, question, answer."""
        while True:
            await self._free.wait()
            while not self._audio.empty():
                self._audio.get_nowait()
            stage = PipelineStage.STT if self._listen_next else PipelineStage.WAKE_WORD
            self._woken, self._listen_next, self._problem, self._answer = self._listen_next, False, None, None
            try:
                await self.async_accept_pipeline_from_satellite(self._chunks(), start_stage=stage)
                if self._answer:
                    await self._answer
            except asyncio.CancelledError:
                if asyncio.current_task().cancelling():
                    raise
                continue  # only the pipeline was cancelled, by an announcement
            except Exception as err:  # noqa: BLE001  whatever an engine throws, the next question should work
                self._problem = str(err) or type(err).__name__
            if self._problem:
                LOGGER.warning("Voice: %s", self._problem)
                if not self._woken:  # no wake word engine, for example. Don't try again all the time
                    await self._tell(state="trouble")
                    await asyncio.sleep(self.pause)
            await asyncio.sleep(0.1)

    @callback
    def on_pipeline_event(self, event: PipelineEvent) -> None:
        data = event.data or {}
        match event.type:
            case PipelineEventType.RUN_START:
                self._tts = (data.get("tts_output") or {}).get("token")
            case PipelineEventType.WAKE_WORD_START:
                self._background(self._tell(state="idle"), "state")
            case PipelineEventType.WAKE_WORD_END:
                self._woken = True
            case PipelineEventType.STT_START:
                self._background(self._tell(state="listening"), "state")
            case PipelineEventType.STT_VAD_END | PipelineEventType.STT_END:
                self._background(self._tell(state="thinking"), "state")
            case PipelineEventType.INTENT_PROGRESS if data.get("tts_start_streaming"):
                self._start_answer()
            case PipelineEventType.INTENT_END:
                self._listen_next = bool((data.get("intent_output") or {}).get("continue_conversation"))
            case PipelineEventType.TTS_END:
                self._tts = (data.get("tts_output") or {}).get("token") or self._tts
                self._start_answer()
            case PipelineEventType.ERROR if data.get("code") not in HARMLESS:
                self._problem = data.get("message") or data.get("code")

    @callback
    def _start_answer(self) -> None:
        if self._answer is None and self._tts and (stream := tts.async_get_stream(self.hass, self._tts)):
            self._answer = self._background(self._respond(stream), "answer")

    async def _respond(self, stream: tts.ResultStream) -> None:
        try:
            await self._speak(stream)
        finally:
            self.tts_response_finished()

    # --- Speaking ---------------------------------------------------------------
    async def _speak(self, *sources: tts.ResultStream | str) -> None:
        """Returns once everything was heard."""
        async with self._speaking:
            if self._ws is None:
                raise HomeAssistantError(translation_domain=DOMAIN, translation_key="unreachable", translation_placeholders={"error": "voice"})
            self._played.clear()
            await self._tell(state="speaking")
            try:
                for source in sources:
                    async for chunk in self._pcm(source):
                        await self._ws.send_bytes(chunk)
            except (AttributeError, aiohttp.ClientError, ConnectionError) as err:  # the connection ended in the middle
                raise HomeAssistantError(translation_domain=DOMAIN, translation_key="unreachable", translation_placeholders={"error": "voice"}) from err
            await self._tell(said=True)
            with contextlib.suppress(TimeoutError):
                async with asyncio.timeout(15):
                    await self._played.wait()

    async def _pcm(self, source: tts.ResultStream | str) -> AsyncGenerator[bytes]:
        """Anything ffmpeg can read -> what the device plays. An address is only ever one that Home Assistant itself resolved."""
        url = source if isinstance(source, str) else None
        proc = await asyncio.create_subprocess_exec(
            ffmpeg.get_ffmpeg_manager(self.hass).binary, "-nostdin", "-loglevel", "error", "-protocol_whitelist", "pipe,http,https,tcp,tls,crypto",
            "-i", url or "pipe:0", "-vn", "-f", "s16le", "-ac", "2", "-ar", "48000", "pipe:1",
            stdin=asyncio.subprocess.DEVNULL if url else asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
        )

        async def feed() -> None:
            with contextlib.suppress(ConnectionError):
                async for data in source.async_stream_result():
                    proc.stdin.write(data)
                    await proc.stdin.drain()
            proc.stdin.close()

        job = None if url else self._background(feed(), "feed")
        try:
            while chunk := await proc.stdout.read(19200):
                yield chunk
        finally:
            if job:
                job.cancel()
            if proc.returncode is None:
                with contextlib.suppress(ProcessLookupError):
                    proc.kill()
            await proc.wait()

    async def async_announce(self, announcement: AssistSatelliteAnnouncement) -> None:
        self._free.clear()
        try:
            await self._cancel_running_pipeline()
            stream = tts.async_get_stream(self.hass, announcement.tts_token) if announcement.tts_token else None
            await self._speak(*filter(None, (announcement.preannounce_media_id, stream or announcement.media_id)))
        finally:
            self._free.set()

    async def async_start_conversation(self, start_announcement: AssistSatelliteAnnouncement) -> None:
        self._listen_next = True
        try:
            await self.async_announce(start_announcement)
        except BaseException:
            self._listen_next = False
            raise
