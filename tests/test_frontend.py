"""Exercise card registration with Home Assistant's Lovelace resource storage."""

import asyncio
from importlib import import_module
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest


@pytest.mark.parametrize(
    ("legacy_lovelace", "saved_version"),
    [(False, None), (False, "1.0"), (True, None)],
)
def test_card_is_registered_during_setup(tmp_path, legacy_lovelace, saved_version):
    core = pytest.importorskip("homeassistant.core")
    dashboard = import_module("homeassistant.components.lovelace.dashboard")
    storage = import_module("homeassistant.components.lovelace.resources")
    integration = import_module("custom_components.birdnet_go")
    const = import_module("custom_components.birdnet_go.const")
    card_path = f"{const.FRONTEND_URL_BASE}/birdnet-go-card.js"

    async def exercise_registration():
        hass = core.HomeAssistant(str(tmp_path))
        hass.http = SimpleNamespace(async_register_static_paths=AsyncMock())
        resources = storage.ResourceStorageCollection(
            hass, dashboard.LovelaceStorage(hass, None)
        )
        if legacy_lovelace:
            hass.data["lovelace"] = {"mode": "storage", "resources": resources}
        else:
            hass.data["lovelace"] = SimpleNamespace(
                resource_mode="storage", resources=resources
            )

        if saved_version:
            await resources.store.async_save(
                {
                    "items": [
                        {
                            "id": "birdnet-card",
                            "type": "module",
                            "url": f"{card_path}?v={saved_version}",
                        },
                        {"id": "other", "type": "module", "url": "/local/other.js"},
                    ],
                }
            )
        assert not resources.loaded

        assert await integration.async_setup(hass, {})
        assert resources.loaded
        hass.http.async_register_static_paths.assert_awaited_once()

        assert await integration.async_setup(hass, {})
        items = resources.async_items()
        cards = [item for item in items if item["url"].split("?")[0] == card_path]
        assert len(cards) == 1
        assert cards[0]["url"] == f"{card_path}?v={const.INTEGRATION_VERSION}"
        if saved_version:
            assert cards[0]["id"] == "birdnet-card"
            assert any(item["url"] == "/local/other.js" for item in items)

    asyncio.run(exercise_registration())
