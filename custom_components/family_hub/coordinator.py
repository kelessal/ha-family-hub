"""Polls one printer's state and capabilities."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import DOMAIN, SCAN_INTERVAL
from .ipp_client import Printer, PrinterError, PrinterInfo

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry

_LOGGER = logging.getLogger(__name__)


class PrinterCoordinator(DataUpdateCoordinator[PrinterInfo]):
    """One printer, read every minute."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, key: str, name: str, printer: Printer) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} {name}",
            update_interval=SCAN_INTERVAL,
        )
        self.key = key
        self.printer_name = name
        self.printer = printer

    async def _async_update_data(self) -> PrinterInfo:
        try:
            return await self.printer.info()
        except PrinterError as error:
            raise UpdateFailed(f"Printer {self.printer_name} did not answer: {error}") from error
