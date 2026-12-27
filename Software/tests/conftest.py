import os, sys
import pytest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "control"))

@pytest.fixture(autouse=True)
def english():
    """The language is global, so every test starts and ends in English."""
    import i18n
    i18n.use("en"); yield; i18n.use("en")
