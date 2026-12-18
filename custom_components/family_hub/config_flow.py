"""Config flow: the Family Hub address, printers by hand or found with zeroconf."""

from __future__ import annotations

import hashlib
from typing import Any

import voluptuous as vol
from yarl import URL

from homeassistant.config_entries import (
    SOURCE_IGNORE,
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo

from .const import (
    CONF_KEY,
    CONF_NAME,
    CONF_PRINTER_URI,
    CONF_PRINTERS,
    CONF_REMOVE,
    CONF_URI,
    CONF_URL,
    DEFAULT_URL,
    DOMAIN,
)
from .ipp_client import Printer, PrinterError


class InvalidPrinter(Exception):
    """The printer address is wrong or the printer does not answer."""

    def __init__(self, error: str) -> None:
        super().__init__(error)
        self.error = error


def normalize_url(value: str) -> str | None:
    """The Family Hub origin, or nothing if it is not an http(s) address."""
    try:
        url = URL(value.strip())
    except ValueError:
        return None
    if url.scheme not in ("http", "https") or not url.host:
        return None
    return str(url.origin())


def printer_key(uuid: str | None, uri: str) -> str:
    """A stable id for a printer: its UUID, else a hash of its address."""
    if uuid:
        return "printer_" + uuid.lower().removeprefix("urn:uuid:")
    return "printer_" + hashlib.sha256(uri.encode()).hexdigest()[:16]


async def probe_printer(hass: HomeAssistant, uri: str, name: str | None = None) -> dict[str, str]:
    """Asks the printer for its attributes and returns the stored printer."""
    try:
        url = URL(uri.strip())
    except ValueError as error:
        raise InvalidPrinter("invalid_printer_uri") from error
    if url.scheme not in ("ipp", "ipps") or not url.host:
        raise InvalidPrinter("invalid_printer_uri")
    printer = Printer(str(url), async_get_clientsession(hass, verify_ssl=False))
    try:
        info = await printer.info()
    except PrinterError as error:
        raise InvalidPrinter("cannot_connect") from error
    return {
        CONF_KEY: printer_key(info.uuid, str(url)),
        CONF_URI: str(url),
        CONF_NAME: name or info.name or info.model or url.host,
    }


def with_printer(options: dict[str, Any], printer: dict[str, str]) -> dict[str, Any]:
    """Options with the printer added or replaced."""
    printers = [item for item in options.get(CONF_PRINTERS, []) if item[CONF_KEY] != printer[CONF_KEY]]
    return {**options, CONF_PRINTERS: [*printers, printer]}


class FamilyHubConfigFlow(ConfigFlow, domain=DOMAIN):
    """Sets up Family Hub once; discovered printers join that entry."""

    VERSION = 1

    def __init__(self) -> None:
        self._discovered: dict[str, str] | None = None

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Adding and removing printers, changing the address."""
        return FamilyHubOptionsFlow()

    @callback
    def _main_entry(self) -> ConfigEntry | None:
        return next(iter(self._async_current_entries(include_ignore=False)), None)

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Asks for the Family Hub address and, optionally, one printer."""
        if self._main_entry():
            return self.async_abort(reason="single_instance_allowed")
        errors: dict[str, str] = {}
        if user_input is not None:
            url = normalize_url(user_input[CONF_URL])
            options: dict[str, Any] = {CONF_PRINTERS: []}
            if url is None:
                errors[CONF_URL] = "invalid_url"
            elif uri := user_input.get(CONF_PRINTER_URI):
                try:
                    options = with_printer(options, await probe_printer(self.hass, uri))
                except InvalidPrinter as error:
                    errors[CONF_PRINTER_URI] = error.error
            if not errors and url:
                return self.async_create_entry(title="Family Hub", data={CONF_URL: url}, options=options)
        schema = vol.Schema(
            {
                vol.Required(CONF_URL, default=DEFAULT_URL): cv.string,
                vol.Optional(CONF_PRINTER_URI): cv.string,
            }
        )
        return self.async_show_form(
            step_id="user", data_schema=self.add_suggested_values_to_schema(schema, user_input), errors=errors
        )

    async def async_step_zeroconf(self, discovery_info: ZeroconfServiceInfo) -> ConfigFlowResult:
        """A printer announced itself on the network."""
        properties = discovery_info.properties
        scheme = "ipps" if discovery_info.type.startswith("_ipps.") else "ipp"
        path = str(properties.get("rp") or "ipp/print").lstrip("/")
        uri = str(URL.build(scheme=scheme, host=discovery_info.host, port=discovery_info.port or 631, path=f"/{path}"))
        uuid = properties.get("UUID") or properties.get("uuid")
        key = printer_key(str(uuid) if uuid else None, uri)
        await self.async_set_unique_id(key)
        entry = self._main_entry()
        if entry and any(item[CONF_KEY] == key for item in entry.options.get(CONF_PRINTERS, [])):
            return self.async_abort(reason="already_configured")
        name = str(properties.get("ty") or discovery_info.name.split(".")[0])
        self._discovered = {CONF_KEY: key, CONF_URI: uri, CONF_NAME: name}
        self.context["title_placeholders"] = {"name": name}
        return await self.async_step_zeroconf_confirm()

    async def async_step_zeroconf_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Adds the found printer; asks the address if Family Hub is not set up yet."""
        assert self._discovered is not None
        entry = self._main_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            if entry:
                options = with_printer(dict(entry.options), self._discovered)
                self.hass.config_entries.async_update_entry(entry, options=options)
                return self.async_abort(reason="printer_added")
            url = normalize_url(user_input.get(CONF_URL, ""))
            if url:
                options = with_printer({CONF_PRINTERS: []}, self._discovered)
                return self.async_create_entry(title="Family Hub", data={CONF_URL: url}, options=options)
            errors[CONF_URL] = "invalid_url"
        schema = vol.Schema({} if entry else {vol.Required(CONF_URL, default=DEFAULT_URL): cv.string})
        return self.async_show_form(
            step_id="zeroconf_confirm",
            data_schema=schema,
            errors=errors,
            description_placeholders={"name": self._discovered[CONF_NAME], "uri": self._discovered[CONF_URI]},
        )


class FamilyHubOptionsFlow(OptionsFlow):
    """Printers and the address of an existing entry."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """What to change."""
        return self.async_show_menu(step_id="init", menu_options=["add_printer", "remove_printers", "address"])

    async def async_step_add_printer(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """A printer by its ipp:// or ipps:// address."""
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                printer = await probe_printer(self.hass, user_input[CONF_PRINTER_URI], user_input.get(CONF_NAME))
            except InvalidPrinter as error:
                errors[CONF_PRINTER_URI] = error.error
            else:
                return self.async_create_entry(data=with_printer(dict(self.config_entry.options), printer))
        schema = vol.Schema({vol.Required(CONF_PRINTER_URI): cv.string, vol.Optional(CONF_NAME): cv.string})
        return self.async_show_form(
            step_id="add_printer", data_schema=self.add_suggested_values_to_schema(schema, user_input), errors=errors
        )

    async def async_step_remove_printers(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Removes the chosen printers."""
        printers = self.config_entry.options.get(CONF_PRINTERS, [])
        if user_input is not None:
            removed = set(user_input.get(CONF_REMOVE, []))
            kept = [item for item in printers if item[CONF_KEY] not in removed]
            return self.async_create_entry(data={**self.config_entry.options, CONF_PRINTERS: kept})
        choices = {item[CONF_KEY]: f"{item[CONF_NAME]} ({item[CONF_URI]})" for item in printers}
        schema = vol.Schema({vol.Optional(CONF_REMOVE, default=[]): cv.multi_select(choices)})
        return self.async_show_form(step_id="remove_printers", data_schema=schema)

    async def async_step_address(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """The Family Hub address the print service trusts."""
        errors: dict[str, str] = {}
        if user_input is not None:
            url = normalize_url(user_input[CONF_URL])
            if url:
                self.hass.config_entries.async_update_entry(self.config_entry, data={CONF_URL: url})
                return self.async_create_entry(data=dict(self.config_entry.options))
            errors[CONF_URL] = "invalid_url"
        current = self.config_entry.data.get(CONF_URL, DEFAULT_URL)
        schema = vol.Schema({vol.Required(CONF_URL, default=current): cv.string})
        return self.async_show_form(step_id="address", data_schema=schema, errors=errors)
