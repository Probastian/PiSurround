"""Constants."""
import logging

DOMAIN = "pisurround"
DEFAULT_PORT = 8080
CONF_VOICE = "voice_token"  # allows this Home Assistant to listen, agreed to at the device
LOGGER = logging.getLogger(__package__)

# Kind of source -> display. Proper names, so not translated.
SOURCES = {"tv": "TV", "airplay": "AirPlay", "spotify": "Spotify", "bluetooth": "Bluetooth", "media": "Home Assistant"}
FORMATS = ["none", "checking", "pcm", "dolby_digital", "dts", "unsupported", "suspect"]
