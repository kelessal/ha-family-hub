"""One print job: download from Family Hub, send to the printer, watch it, report back."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
import logging
import time
from typing import Any

from aiohttp import ClientError, ClientSession, ClientTimeout

from homeassistant.core import HomeAssistant

from .const import (
    DOWNLOAD_TIMEOUT,
    EVENT_PRINT_RESULT,
    MAX_DOCUMENT_BYTES,
    MESSAGE_MAX,
    RESULT_TIMEOUT,
    STATUS_FAILED,
    STATUS_PRINTED,
    STATUS_PRINTING,
    WATCH_INTERVAL,
    WATCH_LIMIT,
)
from .ipp_client import Printer, PrinterError, PrinterInfo

_LOGGER = logging.getLogger(__name__)

CHUNK = 64 * 1024
OCTET_STREAM = "application/octet-stream"


class JobError(Exception):
    """The job failed; the message goes to Family Hub as is."""


@dataclass
class PrintRequest:
    """The service call, checked."""

    entity_id: str
    job_id: str
    url: str
    result_url: str
    token: str
    document_name: str
    content_type: str
    copies: int
    sides: str | None
    color_mode: str | None
    media: str | None


class PrintJob:
    """Runs one job to its end; never raises."""

    def __init__(self, hass: HomeAssistant, session: ClientSession, printer: Printer, request: PrintRequest) -> None:
        self._hass = hass
        self._session = session
        self._printer = printer
        self._request = request
        self._printer_job: str | None = None

    @property
    def _auth(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._request.token}"}

    async def run(self) -> None:
        """Downloads, prints and watches the job, reporting every step."""
        try:
            await self._run()
        except JobError as error:
            await self._report(STATUS_FAILED, str(error))
        except Exception:
            _LOGGER.exception("Print job %s failed unexpectedly", self._request.job_id)
            await self._report(STATUS_FAILED, "Home Assistant'ta beklenmeyen bir hata oluştu")

    async def _run(self) -> None:
        info = await self._printer_info()
        data = await self._download()
        job_id = await self._send(data, info)
        del data
        self._printer_job = str(job_id) if job_id is not None else None
        await self._report(STATUS_PRINTING)
        if job_id is None:
            await self._report(STATUS_PRINTED)
            return
        await self._watch(job_id)

    async def _download(self) -> bytes:
        timeout = ClientTimeout(total=DOWNLOAD_TIMEOUT)
        try:
            async with self._session.get(
                self._request.url, headers=self._auth, timeout=timeout, allow_redirects=False
            ) as response:
                if response.status != 200:
                    raise JobError(f"Belge indirilemedi (HTTP {response.status})")
                if (response.content_length or 0) > MAX_DOCUMENT_BYTES:
                    raise JobError("Belge 50 MB'tan büyük")
                chunks: list[bytes] = []
                size = 0
                async for chunk in response.content.iter_chunked(CHUNK):
                    size += len(chunk)
                    if size > MAX_DOCUMENT_BYTES:
                        raise JobError("Belge 50 MB'tan büyük")
                    chunks.append(chunk)
        except (ClientError, TimeoutError) as error:
            raise JobError(f"Belge indirilemedi ({type(error).__name__})") from error
        if size == 0:
            raise JobError("Belge boş geldi")
        return b"".join(chunks)

    async def _printer_info(self) -> PrinterInfo:
        try:
            return await self._printer.info()
        except PrinterError as error:
            raise JobError(f"Yazıcıya ulaşılamadı: {error}") from error

    def _format(self, info: PrinterInfo) -> str:
        wanted = self._request.content_type
        if not info.formats or wanted in info.formats:
            return wanted
        if OCTET_STREAM in info.formats:
            return OCTET_STREAM
        raise JobError(f"Yazıcı bu belge türünü basamıyor ({wanted})")

    def _job_attributes(self, info: PrinterInfo) -> dict[str, Any]:
        request = self._request
        attributes: dict[str, Any] = {"copies": request.copies}
        if request.sides and (not info.sides or request.sides in info.sides):
            attributes["sides"] = request.sides
        if request.color_mode and request.color_mode != "auto" and (info.color or request.color_mode == "monochrome"):
            attributes["print-color-mode"] = request.color_mode
        if request.media and (not info.media or request.media in info.media):
            attributes["media"] = request.media
        return attributes

    async def _send(self, data: bytes, info: PrinterInfo) -> int | None:
        try:
            return await self._printer.print_job(
                data=data,
                document_format=self._format(info),
                job_name=self._request.document_name[:255],
                job_attributes=self._job_attributes(info),
            )
        except PrinterError as error:
            raise JobError(f"Yazıcı işi kabul etmedi: {error}") from error

    async def _watch(self, job_id: int) -> None:
        deadline = time.monotonic() + WATCH_LIMIT
        last_error: str | None = None
        while time.monotonic() < deadline:
            await asyncio.sleep(WATCH_INTERVAL)
            try:
                state = await self._printer.job_state(job_id)
            except PrinterError as error:
                last_error = str(error)
                continue
            if state.completed:
                await self._report(STATUS_PRINTED)
                return
            if state.finished:
                raise JobError(f"Yazıcı işi bitirmedi: {state.message or 'iptal edildi'}")
        reason = f" ({last_error})" if last_error else ""
        raise JobError(f"Yazıcı işi 10 dakikada bitirmedi{reason}")

    async def _report(self, status: str, message: str | None = None) -> None:
        request = self._request
        body: dict[str, Any] = {"status": status}
        if message:
            body["message"] = message[:MESSAGE_MAX]
        if self._printer_job:
            body["printer_job"] = self._printer_job[:100]
        self._hass.bus.async_fire(
            EVENT_PRINT_RESULT,
            {"job_id": request.job_id, "printer": request.entity_id, **body},
        )
        try:
            async with self._session.post(
                request.result_url,
                json=body,
                headers=self._auth,
                timeout=ClientTimeout(total=RESULT_TIMEOUT),
                allow_redirects=False,
            ) as response:
                if response.status >= 300:
                    _LOGGER.warning(
                        "Family Hub did not take result %s of job %s (HTTP %s)",
                        status,
                        request.job_id,
                        response.status,
                    )
        except (ClientError, TimeoutError) as error:
            _LOGGER.warning(
                "Could not report result %s of job %s: %s", status, request.job_id, type(error).__name__
            )
