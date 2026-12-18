"""Constants of the Family Hub integration."""

from __future__ import annotations

from datetime import timedelta
from typing import Final

DOMAIN: Final = "family_hub"

CONF_URL: Final = "url"
CONF_PRINTER_URI: Final = "printer_uri"
CONF_PRINTERS: Final = "printers"
CONF_NAME: Final = "name"
CONF_KEY: Final = "key"
CONF_URI: Final = "uri"
CONF_REMOVE: Final = "remove"

DEFAULT_URL: Final = "https://home-ai-center.com"

SERVICE_PRINT: Final = "print"
EVENT_PRINT_RESULT: Final = "family_hub_print_result"
PRINTER_MARK: Final = "family_hub_printer"

STATUS_PRINTING: Final = "printing"
STATUS_PRINTED: Final = "printed"
STATUS_FAILED: Final = "failed"

CONTENT_TYPES: Final = ("application/pdf", "image/jpeg", "image/png")
SIDES: Final = ("one-sided", "two-sided-long-edge", "two-sided-short-edge")
COLOR_MODES: Final = ("auto", "color", "monochrome")

MAX_COPIES: Final = 20
MAX_DOCUMENT_BYTES: Final = 50 * 1024 * 1024
DOWNLOAD_TIMEOUT: Final = 60
RESULT_TIMEOUT: Final = 15
IPP_TIMEOUT: Final = 10
IPP_SEND_TIMEOUT: Final = 120
WATCH_INTERVAL: Final = 5
WATCH_LIMIT: Final = 600
MESSAGE_MAX: Final = 500
MEDIA_MAX: Final = 40

SCAN_INTERVAL: Final = timedelta(seconds=60)

PRINTER_STATES: Final = {3: "idle", 4: "printing", 5: "stopped"}
