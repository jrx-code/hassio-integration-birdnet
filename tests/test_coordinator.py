"""Regression tests using the real Home Assistant coordinator when installed."""

import asyncio
import json
from datetime import datetime
from importlib import import_module
from unittest.mock import Mock
from zoneinfo import ZoneInfo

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


@pytest.mark.parametrize("size", [0, 30, 31, 64, 129, 1031])
def test_daily_complete(size):
    pytest.importorskip("homeassistant.core")
    module = import_module("birdnet_go.coordinator")
    rows = [{"scientific_name": str(i), "count": i + 1} for i in range(size)]

    async def fetch(path, params):
        assert path == module.API_PATH_DAILY
        assert set(params) == {"date", "limit"}
        return rows[: params["limit"]]

    result = asyncio.run(module.BirdNetGoCoordinator._daily(Mock(_get_json=fetch)))  # noqa: SLF001
    assert result == rows
    assert (
        module.daily_to_fields(result, "")["detections_today"] == size * (size + 1) // 2
    )


def test_day_change(monkeypatch):
    pytest.importorskip("homeassistant.core")
    module = import_module("birdnet_go.coordinator")

    tz = ZoneInfo("Europe/Warsaw")
    before = datetime(2026, 12, 22, 23, 59, tzinfo=tz)
    after = datetime(2026, 12, 23, tzinfo=tz)
    monkeypatch.setattr(
        module.dt_util, "now", Mock(side_effect=[before, after, after, after])
    )

    async def fetch(path, params):
        return [{"date": params["date"]}]

    assert asyncio.run(module.BirdNetGoCoordinator._daily(Mock(_get_json=fetch))) == [  # noqa: SLF001
        {"date": "2026-12-23"}
    ]


def test_sse_during_summary_and_disconnect(tmp_path, monkeypatch):
    core = pytest.importorskip("homeassistant.core")
    module = import_module("birdnet_go.coordinator")
    monkeypatch.setattr(
        import_module("homeassistant.helpers.frame"), "report_usage", Mock()
    )
    monkeypatch.setattr(module, "async_get_clientsession", Mock())

    async def run():
        coordinator = module.BirdNetGoCoordinator(
            core.HomeAssistant(str(tmp_path)), "https://example.org", True
        )
        calls = []

        async def fetch(path, **kwargs):
            calls.append(path)
            if path == module.API_PATH_DAILY:
                return [{"count": 4}]
            if path == module.API_PATH_SUMMARY:
                coordinator._handle_sse_event(  # noqa: SLF001
                    'data: {"commonName":"Sparrow","confidence":0.29}'
                )
                raise TimeoutError
            assert path == module.API_PATH_RECENT
            return [
                {
                    "commonName": "Crow",
                    "confidence": 0.96,
                    "timestamp": "2026-01-02T04:05:06+01:00",
                }
            ]

        monkeypatch.setattr(coordinator, "_get_json", fetch)
        try:
            coordinator.data = await coordinator._async_update_data()  # noqa: SLF001
            assert coordinator.data["last_detection"] == "Sparrow"
            assert coordinator.data["last_detection_confidence"] == 29
            coordinator.data["last_detection_time"] = "2026-01-02T03:04:05Z"
            data = await coordinator._async_update_data()  # noqa: SLF001
            assert data["last_detection"] == "Crow"
            assert data["detections_today"] == 4
            assert calls.count(module.API_PATH_SUMMARY) == 1
            coordinator.data["last_detection_time"] = "2026-01-02T03:06:00Z"
            data = await coordinator._async_update_data()  # noqa: SLF001
            assert data["last_detection"] == "Sparrow"
        finally:
            await coordinator.async_shutdown()

    asyncio.run(run())


def test_summary_recovers_after_startup_timeout(tmp_path, monkeypatch):
    core = pytest.importorskip("homeassistant.core")
    module = import_module("birdnet_go.coordinator")
    monkeypatch.setattr(
        import_module("homeassistant.helpers.frame"), "report_usage", Mock()
    )
    monkeypatch.setattr(module, "async_get_clientsession", Mock())
    start = module.dt_util.utcnow()

    async def run():
        coordinator = module.BirdNetGoCoordinator(
            core.HomeAssistant(str(tmp_path)), "https://example.org", True
        )
        attempts = []

        async def fetch(path, **kwargs):
            if path == module.API_PATH_SUMMARY:
                attempts.append(minute)
                if len(attempts) != 3:
                    raise module.aiohttp.ClientPayloadError("HTTP 408")
                return [{"count": 926}]
            return []

        monkeypatch.setattr(coordinator, "_get_json", fetch)
        try:
            for minute in (0, 4, 5, 10, 15, 20, 74, 75, 80):
                instant = start + module.timedelta(minutes=minute)
                monkeypatch.setattr(
                    module.dt_util, "utcnow", Mock(return_value=instant)
                )
                coordinator.data = await coordinator._async_update_data()  # noqa: SLF001
                assert coordinator.data["available"]
                assert coordinator.data["total_detections"] == (
                    None if minute < 15 else 926
                )
            assert attempts == [0, 5, 15, 75, 80]
        finally:
            await coordinator.async_shutdown()

    asyncio.run(run())
