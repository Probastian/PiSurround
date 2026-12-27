"""Constants."""
import logging

DOMAIN = "pisurround"
DEFAULT_PORT = 8080
LOGGER = logging.getLogger(__package__)

# Id on the device -> display. Proper names, so not translated.
SOURCES = {"auto": "Auto", "tv": "TV", "airplay": "AirPlay", "spotify": "Spotify", "bluetooth": "Bluetooth"}
FORMATS = ["none", "checking", "pcm", "dolby_digital", "dts", "unsupported", "suspect"]
