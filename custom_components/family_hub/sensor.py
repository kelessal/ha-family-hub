"""One sensor per printer: its IPP printer-state and what it can print."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, PRINTER_MARK, PRINTER_STATES
from .coordinator import PrinterCoordinator

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

    from . import FamilyHubConfigEntry


async def async_setup_entry(
    hass: HomeAssistant,
    entry: FamilyHubConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Adds the printers of the entry."""
    async_add_entities(PrinterSensor(coordinator) for coordinator in entry.runtime_data.coordinators.values())


class PrinterSensor(CoordinatorEntity[PrinterCoordinator], SensorEntity):
    """A printer Family Hub can print on."""

    _attr_has_entity_name = True
    _attr_name = None
    _attr_translation_key = "printer"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = list(PRINTER_STATES.values())

    def __init__(self, coordinator: PrinterCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = coordinator.key
        info = coordinator.data
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, coordinator.key)},
            name=coordinator.printer_name,
            model=info.model if info else None,
        )

    @property
    def native_value(self) -> str | None:
        """idle, printing or stopped."""
        return self.coordinator.data.state if self.coordinator.data else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """What Family Hub reads when a printer is matched."""
        info = self.coordinator.data
        attributes: dict[str, Any] = {PRINTER_MARK: True, "uri": self.coordinator.printer.uri}
        if info is None:
            return attributes
        attributes.update(
            color=info.color,
            sides=info.sides,
            media=info.media,
            document_format_supported=info.formats,
            message=info.message,
        )
        return attributes
