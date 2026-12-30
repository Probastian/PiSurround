"""Sound from Home Assistant to the device. ffmpeg decodes it here, the device only gets raw samples and never an address."""
from __future__ import annotations

import asyncio
from collections.abc import Callable
import contextlib
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
import re
from typing import Any

import aiohttp
from yarl import URL

from homeassistant.components import media_source
from homeassistant.components.ffmpeg import get_ffmpeg_manager
from homeassistant.components.media_player import async_process_play_media_url
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.util import dt as dt_util

from .api import PiSurroundClient, PiSurroundError
from .const import LOGGER

SECOND = 48000 * 2 * 2  # bytes: 48 kHz, stereo, 16 bit
CHUNK = SECOND // 10
AHEAD = SECOND  # how far the device may be behind. Bridges a weak Wi-Fi
WAIT = 30  # seconds until the first sound. Speech is only generated when it is fetched
REPLACED = 4000  # close code of the device: somebody else plays something now

TAG = re.compile(r"\[info\]\s+(title|artist|album|icy-name)\s*: (.*)", re.I)
SONG = re.compile(r"(?:Metadata update for StreamTitle|\[info\]\s+StreamTitle\s*): (.*)")
DURATION = re.compile(r"\[info\]\s+Duration: (\d+):(\d+):([\d.]+)")
FAILED = re.compile(r"^(?:\[[^\]]* @ [^\]]*\] )*\[(?:error|fatal)\] (?:Error opening input files?: )?(.*)")
LISTED = re.compile(r"^(?:File\d+=)?(https?://\S+)\s*$", re.I | re.M)


class NotPlayable(Exception):
    """Nothing to hear at this address."""


@dataclass
class Media:
    """What to play, and what is known about it before."""

    url: str
    title: str | None = None
    name: str | None = None  # of the file, if nothing better is known
    image: str | None = None
    start: float = 0


async def async_find(hass: HomeAssistant, entity_id: str, media_id: str, extra: dict[str, Any]) -> Media:
    """Content id of Home Assistant -> address or file for ffmpeg."""
    more = extra.get("metadata") if isinstance(extra.get("metadata"), dict) else {}
    media = Media("", title=extra.get("title") or more.get("title"), image=extra.get("thumb") or more.get("thumbnail"))
    if media_source.is_media_source_id(media_id):
        item = await media_source.async_resolve_media(hass, media_id, entity_id)
        media_id = item.url
        if path := getattr(item, "path", None):
            media.url, media.name = f"file:{path}", Path(path).stem
            return media
    try:
        media.url = async_process_play_media_url(hass, media_id) if media_id else ""
        address = URL(media.url)
    except ValueError as err:
        raise NotPlayable(str(err)) from err
    # Nothing else: ffmpeg would open files of Home Assistant, too
    if address.scheme not in ("http", "https"):
        raise NotPlayable("only http and https addresses")
    if address.path.lower().endswith((".m3u", ".pls")):  # what many radio stations link to. ffmpeg only knows the kind for HLS
        with contextlib.suppress(aiohttp.ClientError, TimeoutError):
            async with async_get_clientsession(hass).get(address, timeout=aiohttp.ClientTimeout(total=10)) as r:
                if found := LISTED.search((await r.content.read(65536)).decode(errors="replace")):
                    media.url = found[1]
    return media


def arguments(media: Media) -> list[str]:
    if media.url.startswith("file:"):
        limits = ["-protocol_whitelist", "file"]
    else:
        # No reconnect_streamed: whatever comes without a length, like speech, would play again and again
        limits = ["-protocol_whitelist", "http,https,tcp,tls,crypto,data", "-rw_timeout", "15000000", "-reconnect", "1", "-reconnect_delay_max", "5"]
    seek = ["-ss", f"{media.start:.2f}"] if media.start else []
    return ["-nostdin", "-hide_banner", "-nostats", "-loglevel", "level+verbose", *limits, *seek, "-i", media.url,
            "-map", "0:a:0", "-f", "s16le", "-c:a", "pcm_s16le", "-ar", "48000", "-ac", "2", "pipe:1"]  # fmt: skip


class Stream:
    """One piece of media on its way: ffmpeg -> here -> device."""

    def __init__(self, hass: HomeAssistant, client: PiSurroundClient, kind: str, media: Media, changed: Callable[[], None]) -> None:
        self._hass, self._client, self._kind, self._changed = hass, client, kind, changed
        self.media = media
        self.begun, self.ended = asyncio.Event(), asyncio.Event()
        self.error: Exception | None = None
        self.duration: float | None = None
        self.position_at: datetime | None = None
        self._tags: dict[str, str] = {}
        self._song = ""
        self._reason = ""
        self._got = 0
        self._news = asyncio.Event()

    @property
    def track(self) -> dict[str, str]:
        """Same form as the track the device reports."""
        artist, _, title = self._song.rpartition(" - ")
        best = title or self.media.title or self._tags.get("title") or self._tags.get("icy-name") or self.media.name or ""
        return {"title": best, "artist": artist or self._tags.get("artist", ""), "album": self._tags.get("album", "")}

    @property
    def position(self) -> float:
        return self.media.start + self._got / SECOND

    @property
    def radio(self) -> bool:
        return "icy-name" in self._tags and self.duration is None

    async def run(self) -> bool:
        """True when everything was heard, False when somebody else plays something on the device now."""
        self._got = 0
        try:
            proc = await asyncio.create_subprocess_exec(
                get_ffmpeg_manager(self._hass).binary, *arguments(self.media),
                stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
            )  # fmt: skip
        except OSError as err:
            raise NotPlayable(f"ffmpeg: {err.strerror}") from err
        log = asyncio.create_task(self._read_log(proc.stderr))
        try:
            try:
                async with asyncio.timeout(WAIT):
                    first = await self._read(proc.stdout)
                    if not first:
                        await log
            except TimeoutError as err:
                raise NotPlayable("no answer") from err
            if not first:
                raise NotPlayable(self._reason or "no sound")
            try:
                async with self._client.stream(self._kind) as ws:
                    return await self._deliver(ws, first, proc.stdout)
            except (aiohttp.ClientError, TimeoutError) as err:
                raise PiSurroundError(str(err) or type(err).__name__) from err
        finally:
            with contextlib.suppress(ProcessLookupError):
                proc.kill()
            await asyncio.gather(proc.stdout.read(), log)  # empties the pipes, otherwise they stay open
            await proc.wait()

    async def _deliver(self, ws: aiohttp.ClientWebSocketResponse, first: bytes, stdout: asyncio.StreamReader) -> bool:
        listen, feed = asyncio.create_task(self._listen(ws)), asyncio.create_task(self._feed(ws, first, stdout))
        try:
            await asyncio.wait({listen, feed}, return_when=asyncio.FIRST_COMPLETED)
            await asyncio.wait({listen}, timeout=10)  # the last second is still to be heard
        finally:
            listen.cancel()
            feed.cancel()
            await asyncio.gather(listen, feed, return_exceptions=True)
        if ws.close_code not in (aiohttp.WSCloseCode.OK, REPLACED):
            raise PiSurroundError("the device stopped listening")
        return ws.close_code != REPLACED

    async def _listen(self, ws: aiohttp.ClientWebSocketResponse) -> None:
        async for msg in ws:
            if msg.type is aiohttp.WSMsgType.TEXT:
                self._got = msg.json()["got"]
                self._news.set()
                if self.position_at is None:
                    self.begun.set()
                    self.position_at = dt_util.utcnow()
                    self._changed()

    async def _feed(self, ws: aiohttp.ClientWebSocketResponse, data: bytes, stdout: asyncio.StreamReader) -> None:
        sent, track = 0, None
        while data:
            if track != self.track:
                track = self.track
                await ws.send_json({"track": track})
            await ws.send_bytes(data)
            sent += len(data)
            while sent - self._got > AHEAD:
                self._news.clear()
                async with asyncio.timeout(10):  # notices a device that is gone, instead of a heartbeat
                    await self._news.wait()
            data = await self._read(stdout)
        await ws.send_json({"end": True})

    @staticmethod
    async def _read(stdout: asyncio.StreamReader) -> bytes:
        try:
            return await stdout.readexactly(CHUNK)
        except asyncio.IncompleteReadError as err:
            return err.partial[: len(err.partial) // 4 * 4]

    async def _read_log(self, stderr: asyncio.StreamReader) -> None:
        """ffmpeg tells title, duration, the current song of a radio station and the reason of a failure."""
        head = True
        while True:
            try:
                line = (await stderr.readline()).decode(errors="replace")
            except ValueError:  # longer than the buffer
                continue
            if not line:
                return
            if found := FAILED.match(line):
                self._reason = re.sub(r"\w+://\S+", "…", found[1]).strip()  # addresses may contain keys
            elif found := SONG.search(line):
                if self._song != (song := found[1].strip()[:200]):
                    self._song = song
                    self._changed()
            elif head and (found := DURATION.search(line)):
                self.duration = int(found[1]) * 3600 + int(found[2]) * 60 + float(found[3])
            elif head and (found := TAG.search(line)):
                self._tags.setdefault(found[1].lower(), found[2].strip()[:200])
            elif "Output #0" in line:
                head = False


class Player:
    """What this Home Assistant plays on the device: one piece of media, and one announcement over it."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, client: PiSurroundClient, changed: Callable[[], None]) -> None:
        self._hass, self._entry, self._client, self._changed = hass, entry, client, changed
        self._tasks: dict[str, asyncio.Task[None]] = {}
        self.media: Stream | None = None
        self.paused = False

    @property
    def announcing(self) -> bool:
        return "announce" in self._tasks

    async def play(self, kind: str, media: Media) -> None:
        """Returns when media can be heard, or when an announcement was heard to the end."""
        stream = Stream(self._hass, self._client, kind, media, self._changed)
        if old := self._tasks.get(kind):
            old.cancel()
        if kind == "media":
            self.media, self.paused = stream, False
        # ends automatically on unload and when Home Assistant stops
        task = self._tasks[kind] = self._entry.async_create_background_task(self._hass, self._run(kind, stream, old), f"pisurround_{kind}", eager_start=False)
        task.add_done_callback(lambda _: self._done(kind, stream, task))
        self._changed()
        await (stream.begun if kind == "media" else stream.ended).wait()
        if stream.error:
            raise stream.error

    async def _run(self, kind: str, stream: Stream, old: asyncio.Task[None] | None) -> None:
        if old:
            await asyncio.wait({old})
        try:
            # stations drop their listeners now and then
            while await stream.run() and stream.radio and kind == "media" and stream.position > 30:
                pass
        except (NotPlayable, PiSurroundError) as err:
            stream.error = err
            if stream.begun.is_set():
                LOGGER.warning("Playback ended: %s", err)

    def _done(self, kind: str, stream: Stream, task: asyncio.Task[None]) -> None:
        stream.begun.set()
        stream.ended.set()
        if self._tasks.get(kind) is task:
            del self._tasks[kind]
            if kind == "media" and not self.paused:
                self.media = None
            self._changed()

    async def pause(self) -> None:
        """The device gets nothing more, and playing goes on at this point later. Live streams go on live."""
        if (task := self._tasks.get("media")) and self.media:
            self.paused = True
            self.media.media.start = self.media.position if self.media.duration else 0
            await self._cancel(task)

    async def resume(self) -> None:
        if self.paused and self.media:
            await self.play("media", self.media.media)

    async def stop(self) -> None:
        self.media, self.paused = None, False
        await self._cancel(*self._tasks.values())
        self._changed()

    @staticmethod
    async def _cancel(*tasks: asyncio.Task[None]) -> None:
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.wait(tasks)
