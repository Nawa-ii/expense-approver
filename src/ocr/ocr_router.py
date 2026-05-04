"""
src/ocr/ocr_router.py
=====================
File routing layer for OCR extraction.

EN:
    Single entry point for all OCR operations. Validates the uploaded file's
    extension, then delegates to GroqClient.extract().

    Supported extensions: .jpg, .jpeg, .png, .webp, .pdf
    Raises OcrRouterError for unsupported file types.

    This module does NOT perform PDF conversion — that is handled internally
    by GroqClient._encode_file_as_data_url().

TH:
    Entry point เดียวสำหรับ OCR ทั้งหมด ตรวจสอบ extension ของไฟล์ที่อัปโหลด
    จากนั้นมอบหมายให้ GroqClient.extract()

    Extension ที่รองรับ: .jpg, .jpeg, .png, .webp, .pdf
    Raise OcrRouterError สำหรับประเภทไฟล์ที่ไม่รองรับ

    โมดูลนี้ไม่ทำการแปลง PDF — นั่นจัดการภายใน GroqClient._encode_file_as_data_url()
"""

from __future__ import annotations

from pathlib import Path

from src.models.invoice import InvoiceRecord
from src.ocr.groq_client import GroqClient


SUPPORTED_EXTENSIONS: frozenset[str] = frozenset({".jpg", ".jpeg", ".png", ".webp", ".pdf"})


class OcrRouterError(Exception):
    """
    Raised when the uploaded file has an unsupported extension.

    EN: Caught by ExpensePipeline.run() — surfaces as a user-facing error in app.py.
    TH: ถูก catch โดย ExpensePipeline.run() — แสดงเป็น error สำหรับผู้ใช้ใน app.py
    """
    pass


def route_file(file_path: Path) -> InvoiceRecord:
    """
    Validate file extension and route to GroqClient for OCR extraction.

    EN:
        Checks file_path.suffix against SUPPORTED_EXTENSIONS.
        Raises OcrRouterError if extension is unsupported.
        Delegates to GroqClient().extract(file_path) for all supported formats.
        Returns InvoiceRecord from GroqClient with all extracted fields populated.

    TH:
        ตรวจสอบ file_path.suffix กับ SUPPORTED_EXTENSIONS
        Raise OcrRouterError หาก extension ไม่รองรับ
        มอบหมายให้ GroqClient().extract(file_path) สำหรับรูปแบบที่รองรับทั้งหมด
        คืน InvoiceRecord จาก GroqClient พร้อมฟิลด์ที่ดึงออกมาทั้งหมด

    Args:
        file_path (Path): Absolute path to the uploaded invoice file.
                          File must exist on disk (validated by file_handler before call).

    Returns:
        InvoiceRecord: Populated record from Groq Vision extraction.

    Raises:
        OcrRouterError: If file_path.suffix is not in SUPPORTED_EXTENSIONS.
        GroqExtractionError: Propagated from GroqClient if extraction fails after all retries.
    """
    ext = file_path.suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise OcrRouterError(
            f"Unsupported file type '{ext}'. "
            f"Supported: {', '.join(sorted(SUPPORTED_EXTENSIONS))}"
        )
    client = GroqClient()
    return client.extract(file_path)
