"""Konstanten."""
import logging

DOMAIN = "pisurround"
DEFAULT_PORT = 8080
LOGGER = logging.getLogger(__package__)

# Kennung im Gerät -> Anzeige. Eigennamen, deshalb nicht übersetzt.
SOURCES = {"auto": "Auto", "tv": "TV", "airplay": "AirPlay", "spotify": "Spotify", "bluetooth": "Bluetooth"}
FORMATS = ["none", "checking", "pcm", "dolby_digital", "dts", "unsupported", "suspect"]
