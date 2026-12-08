"""Auto-register the bundled `birdnet-go-card` as a Lovelace resource.

No manual "add resource" step for the user — this is the documented
community pattern for shipping a card together with its integration
(register a static path for the JS file, then add/refresh a storage-mode
Lovelace resource entry pointing at it). Only works with Lovelace in
storage mode; YAML-mode dashboards still need the resource added by hand.
"""

from __future__ import annotations

import logging
from pathlib import Path

from homeassistant.components.http import StaticPathConfig
from homeassistant.components.lovelace.resources import ResourceStorageCollection
from homeassistant.core import HomeAssistant

from custom_components.birdnet_go.const import FRONTEND_JS_MODULES, FRONTEND_URL_BASE

_LOGGER = logging.getLogger(__name__)


class JSModuleRegistration:
    """Registers the integration's Lovelace card JS module."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialize the registrar (Lovelace data is fetched on demand)."""
        self.hass = hass

    async def async_register(self) -> None:
        """Register the static path and, in storage mode, the resource."""
        await self._async_register_path()
        lovelace = self.hass.data.get("lovelace")
        # Older Home Assistant releases store Lovelace data as a dictionary.
        resources = (
            lovelace.get("resources")
            if isinstance(lovelace, dict)
            else getattr(lovelace, "resources", None)
        )
        if not isinstance(resources, ResourceStorageCollection):
            _LOGGER.debug(
                "Lovelace resource storage is unavailable; add the %s/%s resource by hand",
                FRONTEND_URL_BASE,
                FRONTEND_JS_MODULES[0]["filename"],
            )
            return

        # Load saved items before the first dashboard requests its modules.
        await resources.async_get_info()
        await self._async_register_modules(resources)

    async def _async_register_path(self) -> None:
        """Serve custom_components/birdnet_go/frontend/ at FRONTEND_URL_BASE."""
        try:
            await self.hass.http.async_register_static_paths(
                [StaticPathConfig(FRONTEND_URL_BASE, str(Path(__file__).parent), False)]
            )
            _LOGGER.debug("Registered static path %s", FRONTEND_URL_BASE)
        except RuntimeError:
            # Already registered (e.g. config entry reload) — not an error.
            _LOGGER.debug("Static path %s already registered", FRONTEND_URL_BASE)

    async def _async_register_modules(
        self, resources: ResourceStorageCollection
    ) -> None:
        """Create or version-bump this integration's Lovelace resources."""
        existing = [
            r for r in resources.async_items() if r["url"].startswith(FRONTEND_URL_BASE)
        ]

        for module in FRONTEND_JS_MODULES:
            url = f"{FRONTEND_URL_BASE}/{module['filename']}"
            match = next((r for r in existing if r["url"].split("?")[0] == url), None)

            if match is None:
                _LOGGER.info("Registering %s v%s", module["name"], module["version"])
                await resources.async_create_item(
                    {"res_type": "module", "url": f"{url}?v={module['version']}"}
                )
                continue

            current_version = (
                match["url"].split("?v=")[-1] if "?v=" in match["url"] else "0"
            )
            if current_version != module["version"]:
                _LOGGER.info(
                    "Updating %s: v%s -> v%s",
                    module["name"],
                    current_version,
                    module["version"],
                )
                await resources.async_update_item(
                    match["id"],
                    {"res_type": "module", "url": f"{url}?v={module['version']}"},
                )
