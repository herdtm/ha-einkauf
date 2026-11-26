"""Shared fixtures. All data is synthetic."""
from unittest.mock import AsyncMock, MagicMock

import pytest
from homeassistant.components.frontend import DATA_EXTRA_MODULE_URL


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Load custom_components/einkauf in every test."""
    yield


@pytest.fixture(autouse=True)
def fake_frontend(hass):
    """The test environment has no frontend package: mark it loaded and collect the card URL."""
    hass.config.components.add("frontend")
    hass.data[DATA_EXTRA_MODULE_URL] = set()
    if getattr(hass, "http", None) is None:
        hass.http = MagicMock(async_register_static_paths=AsyncMock())
    yield


@pytest.fixture(autouse=True)
def own_config_dir(hass, tmp_path):
    """Each test gets its own config folder (receipts database, old file layout)."""
    hass.config.config_dir = str(tmp_path)
    yield


@pytest.fixture(autouse=True)
def no_logo_downloads():
    from unittest.mock import patch
    with patch("custom_components.einkauf.logos.LogoCache._download", AsyncMock()):
        yield
