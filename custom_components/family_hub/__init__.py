"""Family Hub: prints documents from Family Hub on the home's IPP printers."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import voluptuous as vol
from yarl import URL

from homeassistant.config_entries import SOURCE_IGNORE, ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv, device_registry as dr, entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.typing import ConfigType

from .const import (
    COLOR_MODES,
    CONF_KEY,
    CONF_NAME,
    CONF_PRINTERS,
    CONF_URI,
    CONF_URL,
    CONTENT_TYPES,
    DOMAIN,
    MAX_COPIES,
    SERVICE_PRINT,
    SIDES,
)
from .coordinator import PrinterCoordinator
from .ipp_client import Printer
from .print_job import PrintJob, PrintRequest

PLATFORMS = [Platform.SENSOR]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

PRINT_SCHEMA = vol.Schema(
    {
        vol.Required("printer"): cv.entity_id,
        vol.Required("job_id"): vol.All(cv.string, vol.Length(min=1, max=100)),
        vol.Required("url"): vol.All(cv.string, vol.Length(max=2000)),
        vol.Required("result_url"): vol.All(cv.string, vol.Length(max=2000)),
        vol.Required("token"): vol.All(cv.string, vol.Length(min=20, max=200)),
        vol.Optional("document_name", default="Family Hub"): vol.All(cv.string, vol.Length(min=1, max=255)),
        vol.Required("content_type"): vol.In(CONTENT_TYPES),
        vol.Optional("copies", default=1): vol.All(vol.Coerce(int), vol.Range(min=1, max=MAX_COPIES)),
        vol.Optional("sides"): vol.In(SIDES),
        vol.Optional("color_mode"): vol.In(COLOR_MODES),
        vol.Optional("media"): vol.All(cv.string, vol.Length(min=1, max=100)),
    }
)


@dataclass
class FamilyHubData:
    """What a loaded entry keeps."""

    url: str
    coordinators: dict[str, PrinterCoordinator]


type FamilyHubConfigEntry = ConfigEntry[FamilyHubData]


def origin(url: str) -> str | None:
    """scheme://host[:port] of an http(s) address, or nothing."""
    try:
        parsed = URL(url)
    except ValueError:
        return None
    if parsed.scheme not in ("http", "https") or not parsed.host:
        return None
    return str(parsed.origin())


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Registers the print service once."""

    async def handle_print(call: ServiceCall) -> None:
        await _async_print(hass, call)

    hass.services.async_register(DOMAIN, SERVICE_PRINT, handle_print, schema=PRINT_SCHEMA)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: FamilyHubConfigEntry) -> bool:
    """Opens one coordinator per printer."""
    session = async_get_clientsession(hass, verify_ssl=False)
    coordinators: dict[str, PrinterCoordinator] = {}
    for item in entry.options.get(CONF_PRINTERS, []):
        printer = Printer(item[CONF_URI], session)
        coordinator = PrinterCoordinator(hass, entry, item[CONF_KEY], item[CONF_NAME], printer)
        await coordinator.async_refresh()
        coordinators[item[CONF_KEY]] = coordinator
    _forget_removed(hass, entry, set(coordinators))
    entry.runtime_data = FamilyHubData(url=entry.data[CONF_URL], coordinators=coordinators)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    return True


@callback
def _forget_removed(hass: HomeAssistant, entry: ConfigEntry, keys: set[str]) -> None:
    entities = er.async_get(hass)
    for item in er.async_entries_for_config_entry(entities, entry.entry_id):
        if item.unique_id not in keys:
            entities.async_remove(item.entity_id)
    devices = dr.async_get(hass)
    for device in dr.async_entries_for_config_entry(devices, entry.entry_id):
        if not any(domain == DOMAIN and key in keys for domain, key in device.identifiers):
            devices.async_update_device(device.id, remove_config_entry_id=entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: FamilyHubConfigEntry) -> bool:
    """Closes the printers."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def _async_reload(hass: HomeAssistant, entry: FamilyHubConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


@callback
def _loaded_entry(hass: HomeAssistant) -> FamilyHubConfigEntry:
    for entry in hass.config_entries.async_loaded_entries(DOMAIN):
        if entry.source != SOURCE_IGNORE:
            return entry
    raise ServiceValidationError(translation_domain=DOMAIN, translation_key="not_set_up")


@callback
def _coordinator(hass: HomeAssistant, entry: FamilyHubConfigEntry, entity_id: str) -> PrinterCoordinator:
    registry_entry = er.async_get(hass).async_get(entity_id)
    if registry_entry is None or registry_entry.config_entry_id != entry.entry_id:
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="unknown_printer", translation_placeholders={"printer": entity_id}
        )
    coordinator = entry.runtime_data.coordinators.get(registry_entry.unique_id)
    if coordinator is None:
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="unknown_printer", translation_placeholders={"printer": entity_id}
        )
    return coordinator


def _check_origin(entry: FamilyHubConfigEntry, data: dict[str, Any]) -> None:
    allowed = origin(entry.runtime_data.url)
    for field in ("url", "result_url"):
        if allowed is None or origin(data[field]) != allowed:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="foreign_url", translation_placeholders={"field": field}
            )


async def _async_print(hass: HomeAssistant, call: ServiceCall) -> None:
    entry = _loaded_entry(hass)
    data = call.data
    _check_origin(entry, data)
    coordinator = _coordinator(hass, entry, data["printer"])
    request = PrintRequest(
        entity_id=data["printer"],
        job_id=data["job_id"],
        url=data["url"],
        result_url=data["result_url"],
        token=data["token"],
        document_name=data["document_name"],
        content_type=data["content_type"],
        copies=data["copies"],
        sides=data.get("sides"),
        color_mode=data.get("color_mode"),
        media=data.get("media"),
    )
    job = PrintJob(hass, async_get_clientsession(hass), coordinator.printer, request)
    hass.async_create_background_task(job.run(), f"{DOMAIN} print job {request.job_id}")
