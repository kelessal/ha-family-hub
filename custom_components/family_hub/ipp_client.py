"""Talking to a printer over IPP with pyipp (the aioipp distribution)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from aiohttp import ClientSession
from pyipp import IPP
from pyipp.enums import IppJobState, IppOperation, IppTag
from pyipp.exceptions import IPPError
from pyipp.tags import ATTRIBUTE_TAG_MAP

from .const import IPP_SEND_TIMEOUT, IPP_TIMEOUT, MEDIA_MAX, PRINTER_STATES

ATTRIBUTE_TAG_MAP.setdefault("sides", IppTag.KEYWORD)
ATTRIBUTE_TAG_MAP.setdefault("print-color-mode", IppTag.KEYWORD)

USER_NAME = "family-hub"
NOT_FOUND = 0x0406
PRINTER_ATTRIBUTES = [
    "printer-state",
    "printer-state-message",
    "printer-name",
    "printer-info",
    "printer-make-and-model",
    "printer-uuid",
    "color-supported",
    "sides-supported",
    "media-supported",
    "document-format-supported",
]
JOB_ATTRIBUTES = ["job-state", "job-state-message", "job-state-reasons"]
FINISHED = {IppJobState.COMPLETED, IppJobState.CANCELED, IppJobState.ABORTED}


class PrinterError(Exception):
    """The printer refused or could not be reached; the message is safe to show."""


@dataclass
class PrinterInfo:
    """What the sensor shows and the print service needs."""

    state: str | None
    message: str | None
    name: str | None
    model: str | None
    uuid: str | None
    color: bool
    sides: list[str] = field(default_factory=list)
    media: list[str] = field(default_factory=list)
    formats: list[str] = field(default_factory=list)


@dataclass
class JobState:
    """Where a print job is."""

    finished: bool
    completed: bool
    message: str | None


def as_list(value: Any) -> list[str]:
    """IPP gives one value as a scalar and several as a list."""
    if value is None:
        return []
    items = value if isinstance(value, list | tuple) else [value]
    return [str(item) for item in items if item is not None and str(item) != ""]


def as_text(value: Any) -> str | None:
    """The first value as text, or nothing."""
    items = as_list(value)
    return items[0] if items else None


def describe(error: Exception) -> str:
    """A short reason without request data."""
    if isinstance(error, IPPError) and len(error.args) > 1 and isinstance(error.args[1], dict):
        code = error.args[1].get("status-code")
        if isinstance(code, int):
            return f"{error.args[0]} (0x{code:04x})"
    return str(error.args[0]) if error.args else type(error).__name__


def status_code(error: IPPError) -> int | None:
    """The IPP status code of a refused request."""
    if len(error.args) > 1 and isinstance(error.args[1], dict):
        code = error.args[1].get("status-code")
        return code if isinstance(code, int) else None
    return None


class Printer:
    """One IPP printer, by its ipp:// or ipps:// address."""

    def __init__(self, uri: str, session: ClientSession) -> None:
        self.uri = uri
        self._session = session

    def _client(self, timeout: int = IPP_TIMEOUT) -> IPP:
        return IPP(host=self.uri, session=self._session, request_timeout=timeout, verify_ssl=False)

    async def info(self) -> PrinterInfo:
        """Reads the printer's state and capabilities."""
        try:
            response = await self._client().execute(
                IppOperation.GET_PRINTER_ATTRIBUTES,
                {"operation-attributes-tag": {"requested-attributes": PRINTER_ATTRIBUTES}},
            )
        except IPPError as error:
            raise PrinterError(describe(error)) from error
        attributes: dict[str, Any] = next(iter(response.get("printers") or []), {})
        state = attributes.get("printer-state")
        return PrinterInfo(
            state=PRINTER_STATES.get(state) if isinstance(state, int) else None,
            message=as_text(attributes.get("printer-state-message")),
            name=as_text(attributes.get("printer-info")) or as_text(attributes.get("printer-name")),
            model=as_text(attributes.get("printer-make-and-model")),
            uuid=as_text(attributes.get("printer-uuid")),
            color=attributes.get("color-supported") is True,
            sides=as_list(attributes.get("sides-supported")),
            media=as_list(attributes.get("media-supported"))[:MEDIA_MAX],
            formats=as_list(attributes.get("document-format-supported")),
        )

    async def print_job(
        self,
        *,
        data: bytes,
        document_format: str,
        job_name: str,
        job_attributes: dict[str, Any],
    ) -> int | None:
        """Sends the document with Print-Job and returns the printer's job id."""
        message: dict[str, Any] = {
            "operation-attributes-tag": {
                "requesting-user-name": USER_NAME,
                "job-name": job_name,
                "document-format": document_format,
            },
            "data": data,
        }
        if job_attributes:
            message["job-attributes-tag"] = job_attributes
        try:
            response = await self._client(IPP_SEND_TIMEOUT).execute(IppOperation.PRINT_JOB, message)
        except IPPError as error:
            raise PrinterError(describe(error)) from error
        job: dict[str, Any] = next(iter(response.get("jobs") or []), {})
        job_id = job.get("job-id")
        return job_id if isinstance(job_id, int) else None

    async def job_state(self, job_id: int) -> JobState:
        """Reads a job's state with Get-Job-Attributes."""
        try:
            response = await self._client().execute(
                IppOperation.GET_JOB_ATTRIBUTES,
                {"operation-attributes-tag": {"job-id": job_id, "requested-attributes": JOB_ATTRIBUTES}},
            )
        except IPPError as error:
            if status_code(error) == NOT_FOUND:
                return JobState(finished=True, completed=True, message=None)
            raise PrinterError(describe(error)) from error
        job: dict[str, Any] = next(iter(response.get("jobs") or []), {})
        state = job.get("job-state")
        message = as_text(job.get("job-state-message")) or ", ".join(as_list(job.get("job-state-reasons"))) or None
        finished = state in FINISHED
        return JobState(finished=finished, completed=state == IppJobState.COMPLETED, message=message)
