"""Regression tests using the real Home Assistant coordinator when installed."""

import asyncio
import json
from importlib import import_module
from unittest.mock import Mock

import pytest


def test_sse_detections_keep_the_pending_rest_poll(tmp_path, monkeypatch):
    core = pytest.importorskip("homeassistant.core")
    frame = import_module("homeassistant.helpers.frame")
    module = import_module("birdnet_go.coordinator")
    monkeypatch.setattr(frame, "report_usage", Mock())
    monkeypatch.setattr(module, "async_get_clientsession", Mock())

    async def exercise_coordinator():
        hass = core.HomeAssistant(str(tmp_path))
        coordinator = module.BirdNetGoCoordinator(
            hass, "https://birdnet.example.com", True
        )
        coordinator.data["detections_today"] = 41
        coordinator.last_update_success = False

        updates = []
        coordinator.async_add_listener(
            lambda: updates.append(
                (coordinator.data["last_detection"], coordinator.last_update_success)
            )
        )
        pending_refresh = coordinator._unsub_refresh  # noqa: SLF001
        assert pending_refresh is not None

        try:
            for name in ("House Sparrow", "Common Blackbird"):
                event = "data: " + json.dumps({"commonName": name})
                coordinator._handle_sse_event(event)  # noqa: SLF001

            assert coordinator._unsub_refresh is pending_refresh  # noqa: SLF001
            assert updates == [("House Sparrow", True), ("Common Blackbird", True)]
            assert coordinator.data["available"] is True
            assert coordinator.data["detections_today"] == 41
        finally:
            await coordinator.async_shutdown()

    asyncio.run(exercise_coordinator())
