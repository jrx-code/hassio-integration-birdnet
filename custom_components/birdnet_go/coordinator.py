"""Data coordinator for BirdNET-Go.

Combines two data paths against the BirdNET-Go host directly — no MQTT broker
involved:

- REST polling (`DataUpdateCoordinator`, every SCAN_INTERVAL_DAILY) for the
  slow-moving stats (today's/all-time species+detection counts).
- A long-lived SSE connection to `/api/v2/detections/stream` for the
  real-time "last detection" fields, pushed the instant BirdNET-Go emits one.

The REST coordinator publishes polled statistics. SSE notifies entities
immediately while preserving the REST refresh schedule.

The actual payload → field mapping lives in `parsing.py` as plain functions —
this module is just the async plumbing (HTTP, SSE, coordinator lifecycle)
around them.
"""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timedelta
from typing import Any

import aiohttp
from aiohttp import ClientTimeout
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .const import (
    API_PATH_DAILY,
    API_PATH_RECENT,
    API_PATH_STREAM,
    API_PATH_SUMMARY,
    DAILY_FAILURE_TOLERANCE,
    REST_TIMEOUT,
    SCAN_INTERVAL_DAILY,
    SCAN_INTERVAL_SUMMARY,
    SSE_CONNECT_TIMEOUT,
    SSE_RECONNECT_MAX,
    SSE_RECONNECT_MIN,
    SUMMARY_TIMEOUT,
    build_base_url,
)
from .parsing import (
    daily_to_fields,
    detection_to_fields,
    parse_sse_detection,
    summary_to_fields,
)

_LOGGER = logging.getLogger(__name__)


def _empty_data() -> dict[str, Any]:
    return {
        "available": False,
        "detections_today": None,
        "species_today": None,
        "top_species": None,
        "top_species_scientific": None,
        "top_species_count": None,
        "top_species_thumbnail": None,
        "total_species": None,
        "total_detections": None,
        "last_detection": None,
        "last_detection_scientific": None,
        "last_detection_confidence": None,
        "last_detection_time": None,
        "last_detection_image": None,
    }


class BirdNetGoCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Coordinator polling REST stats and streaming SSE detections."""

    def __init__(self, hass: HomeAssistant, host: str, verify_ssl: bool) -> None:
        """Initialize the coordinator for the given BirdNET-Go host."""
        super().__init__(
            hass,
            _LOGGER,
            name="BirdNET-Go",
            update_interval=timedelta(seconds=SCAN_INTERVAL_DAILY),
        )
        self._host = host.strip()
        self._base_url = build_base_url(self._host)
        self._verify_ssl = verify_ssl
        self._session: aiohttp.ClientSession = async_get_clientsession(
            hass, verify_ssl=verify_ssl
        )
        self.data: dict[str, Any] = _empty_data()

        self._sse_task: asyncio.Task | None = None
        self._next_summary_fetch: datetime | None = None
        self._summary_retry = SCAN_INTERVAL_DAILY
        self._daily_failures = 0

    # ------------------------------------------------------------------
    # REST polling
    # ------------------------------------------------------------------

    async def _daily(self) -> list[dict[str, Any]]:
        """Request larger prefixes because the daily API ignores offset and page."""
        for _ in range(2):
            day = dt_util.now().date()
            limit = 64
            while limit <= 65536:
                rows = await self._get_json(
                    API_PATH_DAILY, params={"date": day.isoformat(), "limit": limit}
                )
                if day != dt_util.now().date():
                    break
                if not isinstance(rows, list):
                    raise aiohttp.ClientPayloadError("Invalid daily response")
                if len(rows) < limit:
                    return rows
                limit *= 2
            else:
                raise aiohttp.ClientPayloadError("Daily response still truncated")
        raise aiohttp.ClientPayloadError("Day changed during retry")

    async def _async_update_data(self) -> dict[str, Any]:
        original = self.data
        data = dict(original)

        # Reachability probe. Only the fast daily endpoint gates availability —
        # if it is unreachable the host is genuinely down and every entity
        # should go unavailable. The heavier/optional fetches below must never
        # do that (see their own handlers).
        try:
            data.update(daily_to_fields(await self._daily(), self._base_url))
        except (TimeoutError, aiohttp.ClientError) as err:
            self._daily_failures += 1
            reason = str(err) or type(err).__name__
            # A single stalled poll must not blank the panel: keep the last
            # good values until the host has failed several polls in a row.
            if data["available"] and self._daily_failures < DAILY_FAILURE_TOLERANCE:
                _LOGGER.debug(
                    "BirdNET-Go daily fetch failed (%s/%s), keeping last values: %s",
                    self._daily_failures,
                    DAILY_FAILURE_TOLERANCE,
                    reason,
                )
                return dict(self.data)
            raise UpdateFailed(
                f"BirdNET-Go host {self._base_url} unreachable: {reason}"
            ) from err
        self._daily_failures = 0

        # Cache successful summaries for an hour. On startup a slow database
        # can time out before any totals exist. Retry on the next regular poll
        # and back off on repeated errors without scheduling extra requests.
        now = dt_util.utcnow()
        if self._next_summary_fetch is None or now >= self._next_summary_fetch:
            try:
                data.update(
                    summary_to_fields(
                        await self._get_json(API_PATH_SUMMARY, timeout=SUMMARY_TIMEOUT)
                    )
                )
            except (TimeoutError, aiohttp.ClientError) as err:
                self._next_summary_fetch = now + timedelta(seconds=self._summary_retry)
                self._summary_retry = min(
                    SCAN_INTERVAL_SUMMARY, 2 * self._summary_retry
                )
                _LOGGER.debug(
                    "BirdNET-Go summary fetch failed, keeping last values: %s", err
                )

            else:
                self._next_summary_fetch = now + timedelta(
                    seconds=SCAN_INTERVAL_SUMMARY
                )
                self._summary_retry = SCAN_INTERVAL_DAILY

        # A late database commit can skip SSE even on a healthy connection.
        # Reconcile at each poll without replacing a newer or concurrent push.
        try:
            recent = await self._get_json(API_PATH_RECENT, params={"limit": 1})
            if recent and self.data is original:
                candidate = detection_to_fields(recent[0], self._base_url)
                incoming = dt_util.parse_datetime(
                    candidate["last_detection_time"] or ""
                )
                current = dt_util.parse_datetime(data.get("last_detection_time") or "")
                if current is None or (
                    incoming is not None
                    and dt_util.as_utc(incoming) > dt_util.as_utc(current)
                ):
                    data.update(candidate)
        except (TimeoutError, aiohttp.ClientError) as err:
            _LOGGER.debug("BirdNET-Go recent fetch failed: %s", err)
        if self.data is not original:
            data.update(
                {k: v for k, v in self.data.items() if k.startswith("last_detection")}
            )

        data["available"] = True
        return data

    async def _get_json(
        self,
        path: str,
        params: dict[str, Any] | None = None,
        timeout: float = REST_TIMEOUT,
    ) -> Any:
        async with self._session.get(
            f"{self._base_url}{path}",
            params=params,
            timeout=ClientTimeout(total=timeout),
        ) as resp:
            resp.raise_for_status()
            return await resp.json()

    # ------------------------------------------------------------------
    # SSE push
    # ------------------------------------------------------------------

    def start_sse(self) -> None:
        """Start the background SSE listener task."""
        if self._sse_task is None or self._sse_task.done():
            self._sse_task = self.hass.async_create_background_task(
                self._sse_loop(), name="birdnet_go_sse"
            )

    async def stop_sse(self) -> None:
        """Cancel the background SSE listener task, if running."""
        if self._sse_task is not None:
            self._sse_task.cancel()
            self._sse_task = None

    async def _sse_loop(self) -> None:
        """Reconnect-forever loop reading /api/v2/detections/stream."""
        backoff = SSE_RECONNECT_MIN
        while True:
            try:
                await self._sse_read_once()
                backoff = SSE_RECONNECT_MIN  # clean disconnect, reset backoff
            except asyncio.CancelledError:
                raise
            except Exception as err:  # noqa: BLE001 — reconnect on anything, log and retry
                _LOGGER.debug("BirdNET-Go SSE stream error, reconnecting: %s", err)
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, SSE_RECONNECT_MAX)

    async def _sse_read_once(self) -> None:
        async with self._session.get(
            f"{self._base_url}{API_PATH_STREAM}",
            timeout=ClientTimeout(total=None, sock_connect=SSE_CONNECT_TIMEOUT),
            headers={"Accept": "text/event-stream"},
        ) as resp:
            resp.raise_for_status()
            _LOGGER.debug("BirdNET-Go SSE connected")
            buffer = ""
            async for chunk in resp.content.iter_any():
                buffer += chunk.decode("utf-8", errors="ignore")
                while "\n\n" in buffer:
                    event, buffer = buffer.split("\n\n", 1)
                    self._handle_sse_event(event)

    def _handle_sse_event(self, event: str) -> None:
        data_lines = [
            line[len("data:") :].strip()
            for line in event.splitlines()
            if line.startswith("data:")
        ]
        if not data_lines:
            return
        try:
            payload = json.loads("".join(data_lines))
        except json.JSONDecodeError:
            return

        detection = parse_sse_detection(payload)
        if detection is None:
            return  # connection-confirmation / heartbeat message, not a detection

        new_data = dict(self.data)
        new_data.update(detection_to_fields(detection, self._base_url))
        new_data["available"] = True
        # async_set_updated_data() reschedules polling on every detection.
        self.data = new_data
        self.last_update_success = True
        self.async_update_listeners()
