"""
src/ocr/groq_client.py
======================
Groq Vision API client for structured invoice data extraction.

EN:
    This module is the ONLY place in the codebase that:
    - Imports the `groq` SDK
    - Reads the GROQ_API_KEY environment variable
    - Makes calls to the Groq Vision API using model
      meta-llama/llama-4-scout-17b-16e-instruct

    Supported input formats: JPG, JPEG, PNG, WEBP, PDF
    (PDF pages are converted to base64 image by the caller or
    a pre-processing step; this client sends one image per call.)

    The client sends the invoice image as a base64-encoded payload
    inside a multipart message and instructs Groq to return structured
    JSON with the following fields:
        receipt_number, vendor, date (DD/MM/YYYY CE),
        excl_vat, vat_7pct, incl_vat

    Groq returns structured JSON which is mapped DIRECTLY to an
    InvoiceRecord — no regex parser or template layer is needed.

    Retry policy:
    - Maximum 3 attempts per file
    - Retry on GroqAPIError with status 5xx or on network timeouts
    - Back-off: 2 seconds between retries
    - Timeout per attempt: 30 seconds

    Confidence:
    - Groq Vision does not return per-word confidence scores.
    - InvoiceRecord.confidence is always stored as None.

    API call logging:
    - Every attempt (success or final failure) MUST call ApiLogger.log_call()
    - See src/utils/api_logger.py for the ApiLogger contract

TH:
    โมดูลนี้เป็นที่เดียวในโปรเจกต์ที่:
    - Import groq SDK
    - อ่านตัวแปร environment GROQ_API_KEY
    - ทำ API calls ไปยัง Groq Vision API

    รูปแบบที่รองรับ: JPG, JPEG, PNG, WEBP, PDF

    Client ส่งรูปภาพใบแจ้งหนี้เป็น base64 ใน multipart message
    และสั่ง Groq ให้คืน structured JSON ที่มีฟิลด์:
        receipt_number, vendor, date (DD/MM/YYYY CE),
        excl_vat, vat_7pct, incl_vat

    Groq คืน structured JSON ซึ่ง map โดยตรงไปยัง InvoiceRecord —
    ไม่ต้องใช้ regex parser หรือ template layer

    นโยบาย retry:
    - สูงสุด 3 ครั้งต่อไฟล์
    - Retry เมื่อ GroqAPIError ที่มี status 5xx หรือ network timeout
    - Back-off: 2 วินาทีระหว่าง retry
    - Timeout ต่อครั้ง: 30 วินาที

    Confidence:
    - Groq Vision ไม่คืนค่า per-word confidence
    - InvoiceRecord.confidence จะถูกเก็บเป็น None เสมอ

    การ log API call:
    - ทุก attempt (สำเร็จหรือล้มเหลวสุดท้าย) ต้องเรียก ApiLogger.log_call()
    - ดู src/utils/api_logger.py สำหรับ ApiLogger contract

Constants:
    GROQ_MODEL (str): "meta-llama/llama-4-scout-17b-16e-instruct"
    GROQ_API_TIMEOUT_SECONDS (int): 30
    GROQ_API_MAX_RETRIES (int): 3
    GROQ_API_RETRY_BACKOFF_SECONDS (int): 2
    GROQ_JSON_PROMPT (str): Prompt template instructing Groq to return
                             structured JSON with the six invoice fields.
"""

from __future__ import annotations

import base64
import json
import os
import time
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv

from src.models.invoice import InvoiceRecord, ProcessingStatus
from src.utils.api_logger import ApiLogger


def _to_float(val: object) -> Optional[float]:
    """Cast a JSON value to float; return None for null or non-numeric."""
    if val is None:
        return None
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


def _to_str(val: object) -> Optional[str]:
    """Cast a JSON value to a stripped string; return None for null or blank."""
    if val is None:
        return None
    stripped = str(val).strip()
    return stripped if stripped else None


GROQ_MODEL: str = "meta-llama/llama-4-scout-17b-16e-instruct"
GROQ_API_TIMEOUT_SECONDS: int = 30
GROQ_API_MAX_RETRIES: int = 3
GROQ_API_RETRY_BACKOFF_SECONDS: int = 2

GROQ_JSON_PROMPT: str = (
    "You are an expert invoice data extractor. "
    "Analyse the invoice image and return ONLY a valid JSON object — "
    "no markdown, no explanation, no extra text. "
    "The JSON must contain exactly these six keys:\n"
    "  receipt_number : invoice or receipt number (string or null)\n"
    "  vendor         : vendor or company name (string or null)\n"
    "  date           : invoice date in DD/MM/YYYY format using CE year (string or null)\n"
    "  excl_vat       : total amount excluding VAT (number or null)\n"
    "  vat_7pct       : VAT amount at 7% (number or null)\n"
    "  incl_vat       : total amount including VAT (number or null)\n"
    "Return null for any field you cannot find. "
    "Return CE (Christian Era) year for the date — convert Buddhist Era if needed. "
    "For the vendor field: if the document shows a Thai legal entity name "
    "(บริษัท ... จำกัด format), return that Thai name in full — including the "
    "(สำนักงานใหญ่) suffix if it appears on the document. "
    "If only an English name is printed and no Thai legal entity name is visible, "
    "return the English name exactly as printed. "
    "Do not include internal branch codes such as สาขาที่ followed by a number "
    "(e.g. สาขาที่ 00029) in the vendor name unless that code is part of the "
    "official registered name. "
    "If no formal company name is visible on the document (e.g. a handwritten cash "
    "bill, a simple receipt with only a trade name, or a short English abbreviation "
    "with no registered entity name), return null for vendor — do not invent or "
    "hallucinate a company name. "
    "For receipt_number: prefer the field explicitly labeled as invoice number, "
    "receipt number, or เลขที่ใบกำกับภาษี — ignore other reference codes or "
    "document numbers that are not the primary invoice identifier. "
    "For VAT fields: return null for excl_vat and vat_7pct if no explicit VAT "
    "breakdown section is visible on the document — do not derive or compute these "
    "from a single total amount. "
    "Exception: if a VAT line IS visible but shows 0.00 (VAT-exempt), return 0.00 "
    "— not null. "
    "For amount fields: incl_vat is always the largest amount and excl_vat is "
    "always smaller — never assign the grand total to excl_vat. If you are unsure "
    "which amount is pre-tax, return null for excl_vat and vat_7pct. "
    "Example: {\"receipt_number\": \"INV-001\", \"vendor\": \"Acme Co.\", "
    "\"date\": \"15/04/2025\", \"excl_vat\": 1000.00, \"vat_7pct\": 70.00, "
    "\"incl_vat\": 1070.00}"
)

# MIME types for images that Groq Vision accepts
_MIME_MAP: dict[str, str] = {
    ".jpg":  "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png":  "image/png",
    ".webp": "image/webp",
}


class GroqExtractionError(Exception):
    """
    Raised when the Groq Vision API fails to process a file after all retries.

    EN: Caught by the pipeline orchestrator. Sets InvoiceRecord.status = FAILED.
    TH: ถูก catch โดย pipeline orchestrator ตั้งค่า InvoiceRecord.status = FAILED
    """
    pass


class GroqClient:
    """
    Wraps the Groq Vision API to extract structured invoice data directly
    into an InvoiceRecord — bypassing the regex parser/template layer entirely.

    EN:
        Stateless. Each call to extract() is independent.
        Loads GROQ_API_KEY from environment on first use.
        Raises GroqExtractionError if the API key is missing or all retries fail.
        Groq does not return per-word confidence; confidence is always None.

    TH:
        ไม่มี state แต่ละการเรียก extract() ทำงานอิสระ
        โหลด GROQ_API_KEY จาก environment ครั้งแรกที่ใช้
        Raise GroqExtractionError หาก API key หายไปหรือ retry ทั้งหมดล้มเหลว
        Groq ไม่คืนค่า per-word confidence; confidence จะเป็น None เสมอ
    """

    def extract(self, file_path: Path) -> InvoiceRecord:
        """
        Send an invoice image to Groq Vision and return a populated InvoiceRecord.

        EN:
            Reads the file at file_path, encodes it as base64, and sends it to
            the Groq Vision API inside a multipart message with GROQ_JSON_PROMPT.
            Retries up to GROQ_API_MAX_RETRIES times on 5xx errors or timeouts.
            Sleeps GROQ_API_RETRY_BACKOFF_SECONDS between retries.
            On success: parses Groq's JSON response → InvoiceRecord.
            On final failure: raises GroqExtractionError.
            Always calls ApiLogger.log_call() after the final attempt.
            InvoiceRecord.confidence is always None (Groq has no per-word scores).
            Null fields in Groq response are stored as None on the record.

        TH:
            อ่านไฟล์ที่ file_path เข้ารหัสเป็น base64 และส่งไปยัง Groq Vision API
            ใน multipart message พร้อม GROQ_JSON_PROMPT
            Retry สูงสุด GROQ_API_MAX_RETRIES ครั้งเมื่อ error 5xx หรือ timeout
            หยุด GROQ_API_RETRY_BACKOFF_SECONDS ระหว่าง retry
            สำเร็จ: parse JSON response ของ Groq → InvoiceRecord
            ล้มเหลวสุดท้าย: raise GroqExtractionError
            เรียก ApiLogger.log_call() เสมอหลัง attempt สุดท้าย
            InvoiceRecord.confidence เป็น None เสมอ (Groq ไม่มี per-word scores)
            ฟิลด์ null ใน Groq response เก็บเป็น None บน record

        Args:
            file_path (Path): Absolute path to a JPG, PNG, WEBP, or PDF file.
                              File existence must be validated by caller.

        Returns:
            InvoiceRecord: Populated record with filename="", status=FAILED,
                           confidence=None (all three overwritten by the pipeline
                           orchestrator). Extraction fields populated from Groq
                           JSON; null Groq fields → None.

        Raises:
            GroqExtractionError: If API key is missing, all retries are exhausted,
                                  or Groq returns an unparseable/missing JSON body.
            FileNotFoundError:   If file_path does not exist on disk.
        """
        if not file_path.exists():
            raise FileNotFoundError(f"File not found: {file_path}")

        api_key = self._load_api_key()
        api_logger = ApiLogger(Path("logs") / "api_calls.log")
        image_data_url = self._encode_file_as_data_url(file_path)

        # Deferred import keeps groq SDK mockable in tests via sys.modules patching.
        import groq as groq_sdk  # noqa: PLC0415

        # Build client once — stateless, no benefit to recreating per retry.
        client = groq_sdk.Groq(api_key=api_key, timeout=GROQ_API_TIMEOUT_SECONDS)

        for attempt in range(1, GROQ_API_MAX_RETRIES + 1):
            start_time = time.monotonic()
            try:
                completion = client.chat.completions.create(
                    model=GROQ_MODEL,
                    messages=[
                        {
                            "role": "user",
                            "content": [
                                {
                                    "type": "image_url",
                                    "image_url": {"url": image_data_url},
                                },
                                {
                                    "type": "text",
                                    "text": GROQ_JSON_PROMPT,
                                },
                            ],
                        }
                    ],
                    max_tokens=512,
                )
                elapsed = time.monotonic() - start_time

                raw_content = completion.choices[0].message.content or ""
                record = self._parse_groq_response(raw_content)

                api_logger.log_call(
                    filename=file_path.name,
                    response_time=elapsed,
                    status_code=200,
                    cost_units=0,
                    exit_code="1",
                    error_message="",
                )
                return record

            except Exception as exc:  # broad catch: inspect then re-raise or retry
                elapsed = time.monotonic() - start_time
                error_msg = str(exc)

                # Log every attempt — success and failure — for a complete audit trail.
                api_logger.log_call(
                    filename=file_path.name,
                    response_time=elapsed,
                    status_code=0,
                    cost_units=0,
                    exit_code="",
                    error_message=error_msg,
                )

                if self._is_retryable_error(exc) and attempt < GROQ_API_MAX_RETRIES:
                    time.sleep(GROQ_API_RETRY_BACKOFF_SECONDS)
                    continue

                # Non-retryable error, or all retries exhausted — raise.
                raise GroqExtractionError(
                    f"Groq extraction failed for {file_path.name} "
                    f"after {attempt} attempt(s): {error_msg}"
                ) from exc

        # Unreachable — loop always raises or returns
        raise GroqExtractionError(  # pragma: no cover
            f"All {GROQ_API_MAX_RETRIES} attempts failed for {file_path.name}"
        )

    def _load_api_key(self) -> str:
        """
        Load and return the GROQ_API_KEY from the environment.

        EN:
            Uses python-dotenv to load .env if not already loaded.
            Raises GroqExtractionError if the variable is not set or is empty.

        TH:
            ใช้ python-dotenv โหลด .env หากยังไม่ได้โหลด
            Raise GroqExtractionError หากตัวแปรไม่ถูกตั้งค่าหรือว่างเปล่า

        Returns:
            str: The Groq API key value.

        Raises:
            GroqExtractionError: If GROQ_API_KEY is not set or empty.
        """
        load_dotenv()
        key = os.environ.get("GROQ_API_KEY", "").strip()
        if not key:
            raise GroqExtractionError(
                "GROQ_API_KEY is not set. "
                "Add it to your .env file or environment variables."
            )
        return key

    def _encode_file_as_data_url(self, file_path: Path) -> str:
        """
        Read a file and return it as a base64 data URL for Groq Vision.

        EN:
            Reads the raw bytes of file_path, base64-encodes them, and
            constructs a data URL string: "data:<mime>;base64,<encoded>".
            MIME type is determined from the file extension via _MIME_MAP.
            Falls back to "application/octet-stream" for unknown extensions.

        TH:
            อ่าน raw bytes ของ file_path เข้ารหัส base64 และสร้าง
            data URL string: "data:<mime>;base64,<encoded>"
            MIME type กำหนดจาก extension ผ่าน _MIME_MAP
            ใช้ "application/octet-stream" สำหรับ extension ที่ไม่รู้จัก

        Args:
            file_path (Path): Absolute path to the file to encode.

        Returns:
            str: Base64 data URL string.
        """
        suffix = file_path.suffix.lower()
        if suffix == ".pdf":
            import fitz  # pymupdf — PDF-to-image conversion only
            doc = fitz.open(str(file_path))
            page = doc[0]
            pix = page.get_pixmap(dpi=200)
            raw_bytes = pix.tobytes("png")
            doc.close()
            mime_type = "image/png"
        else:
            mime_type = _MIME_MAP.get(suffix, "application/octet-stream")
            raw_bytes = file_path.read_bytes()
        encoded = base64.b64encode(raw_bytes).decode("ascii")
        return f"data:{mime_type};base64,{encoded}"

    def _parse_groq_response(self, raw_content: str) -> InvoiceRecord:
        """
        Parse Groq's JSON response text into an InvoiceRecord.

        EN:
            Strips markdown fences (```json ... ```) if present.
            Parses the JSON body.
            Maps the six keys to InvoiceRecord fields:
                receipt_number → receipt_number (str | None)
                vendor         → vendor (str | None)
                date           → date (str | None; DD/MM/YYYY CE expected from Groq)
                excl_vat       → excl_vat (float | None)
                vat_7pct       → vat_7pct (float | None)
                incl_vat       → incl_vat (float | None)
            Numeric fields are cast to float if not None.
            Null JSON values → None on the record.
            Returns InvoiceRecord(filename="", status=FAILED, confidence=None);
            orchestrator overwrites these three fields.
            Raises GroqExtractionError if JSON cannot be parsed.

        TH:
            ลบ markdown fences (```json ... ```) หากมี
            Parse JSON body
            Map หกคีย์ไปยังฟิลด์ InvoiceRecord
            ฟิลด์ตัวเลขถูก cast เป็น float หากไม่ใช่ None
            ค่า null ใน JSON → None บน record
            คืน InvoiceRecord(filename="", status=FAILED, confidence=None);
            orchestrator เขียนทับสามฟิลด์นี้
            Raise GroqExtractionError หาก JSON parse ไม่ได้

        Args:
            raw_content (str): Raw text content from Groq completion response.

        Returns:
            InvoiceRecord: Partially populated record (filename, status, confidence
                           are placeholder values to be overwritten by the orchestrator).

        Raises:
            GroqExtractionError: If raw_content cannot be parsed as valid JSON.
        """
        content = raw_content.strip()

        if content.startswith("```"):
            # Extract the body between the opening and closing fence lines.
            content = content.split("\n", 1)[-1].rsplit("```", 1)[0].strip()

        try:
            data = json.loads(content)
        except json.JSONDecodeError as exc:
            raise GroqExtractionError(
                f"Groq returned non-JSON content: {raw_content[:200]!r}"
            ) from exc

        return InvoiceRecord(
            filename="",
            receipt_number=_to_str(data.get("receipt_number")),
            vendor=_to_str(data.get("vendor")),
            date=_to_str(data.get("date")),
            excl_vat=_to_float(data.get("excl_vat")),
            vat_7pct=_to_float(data.get("vat_7pct")),
            incl_vat=_to_float(data.get("incl_vat")),
            status=ProcessingStatus.FAILED,
            confidence=None,
        )

    def _is_retryable_error(self, exc: Exception) -> bool:
        """
        Determine whether an exception from the Groq SDK should trigger a retry.

        EN:
            Returns True for server-side errors (5xx equivalent) and network-level
            errors (connection reset, timeout). Returns False for client-side
            errors (authentication failure, invalid request, etc.).
            Inspects the exception class name and status_code attribute when
            available — avoids a hard import of groq internals for testability.

        TH:
            คืนค่า True สำหรับ server-side errors (เทียบเท่า 5xx) และ
            network errors (connection reset, timeout)
            คืนค่า False สำหรับ client errors (auth failure, invalid request ฯลฯ)
            ตรวจสอบ class name และ status_code attribute เมื่อมี —
            หลีกเลี่ยงการ import groq internals โดยตรงเพื่อความสามารถในการ test

        Args:
            exc (Exception): The exception raised by the Groq SDK or network layer.

        Returns:
            bool: True if the error is retryable; False otherwise.
        """
        # Groq SDK raises groq.APIStatusError subclasses with a status_code attr
        status_code = getattr(exc, "status_code", None)
        if status_code is not None:
            return int(status_code) >= 500

        # Network-level errors (no status code): always retryable
        exc_class = type(exc).__name__
        non_retryable_names = {
            "AuthenticationError",
            "PermissionDeniedError",
            "NotFoundError",
            "UnprocessableEntityError",
        }
        return exc_class not in non_retryable_names
