"""
src/models/invoice.py
=====================
Canonical data models for the Invoice Reader system.

These dataclasses are the single source of truth for invoice data
shapes. All other modules must import from here — never redefine
these structures elsewhere.

Design Rules (EN):
- All monetary fields are float, never str or int.
- All nullable fields must carry Optional[T] annotation and default to None.
- `status` is always set by the pipeline orchestrator, never by OCR modules.
- `confidence` is set by the OCR layer and must NOT be modified by parsers.

กฎการออกแบบ (TH):
- ฟิลด์ตัวเงินทุกตัวต้องเป็น float เท่านั้น ห้ามเป็น str หรือ int
- ฟิลด์ที่เป็น nullable ต้องใส่ annotation Optional[T] และตั้งค่า default เป็น None
- `status` จะถูกกำหนดโดย pipeline orchestrator เท่านั้น ไม่ใช่โดย OCR modules
- `confidence` ถูกกำหนดโดย OCR layer และต้องไม่ถูกแก้ไขโดย parsers
"""

from __future__ import annotations

import enum
from dataclasses import dataclass
from typing import Optional


class ProcessingStatus(enum.Enum):
    """
    Represents the outcome of processing a single invoice file.

    EN: Determines the `status` column value in the CSV output.
    TH: กำหนดค่าในคอลัมน์ `status` ของ CSV output

    Values:
        SUCCESS: All six extraction fields (receipt_number, vendor, date,
                 excl_vat, vat_7pct, incl_vat) are non-null.
        PARTIAL: File was processed but at least one field is null.
        FAILED:  File could not be processed at all (exception raised).
    """
    SUCCESS = "success"
    PARTIAL = "partial"
    FAILED = "failed"


@dataclass
class InvoiceRecord:
    """
    Structured representation of a single processed invoice.

    EN:
        This is the primary data transfer object (DTO) passed between
        pipeline stages. The OCR layer populates `confidence`. The parser
        layer populates extraction fields. The orchestrator sets `status`.

    TH:
        นี่คือ primary data transfer object (DTO) ที่ส่งระหว่าง pipeline stages
        OCR layer จะกำหนด `confidence`
        Parser layer จะกำหนด extraction fields
        Orchestrator จะกำหนด `status`

    Attributes:
        filename (str): Basename of the source file. Never a full path.
        receipt_number (Optional[str]): Receipt or invoice identifier.
            None if not found in the document.
        vendor (Optional[str]): Vendor or company name.
            None if not found.
        date (Optional[str]): Invoice date normalized to DD/MM/YYYY (CE).
            None if not found or unparseable.
        excl_vat (Optional[float]): Total amount excluding VAT.
            None if not found.
        vat_7pct (Optional[float]): VAT amount at 7%.
            None if not found.
        incl_vat (Optional[float]): Total amount including VAT.
            None if not found.
        status (ProcessingStatus): Processing outcome.
            Defaults to FAILED until explicitly set by orchestrator.
        confidence (Optional[float]): Minimum EasyOCR word-level confidence
            across all recognized words. 1.0 for digital PDFs. None if FAILED.
    """
    filename: str
    receipt_number: Optional[str] = None
    vendor: Optional[str] = None
    date: Optional[str] = None
    excl_vat: Optional[float] = None
    vat_7pct: Optional[float] = None
    incl_vat: Optional[float] = None
    status: ProcessingStatus = ProcessingStatus.FAILED
    confidence: Optional[float] = None
