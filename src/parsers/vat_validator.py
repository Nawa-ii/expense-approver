"""
src/parsers/vat_validator.py
============================
VAT arithmetic validation module.

EN:
    Validates that: excl_vat * 1.07 ≈ incl_vat
    Tolerance: ±0.05 (absolute difference)

    If validation fails (and fields are not None), a WARNING must be
    logged via the application logger (from src/utils/logger.py).

    This module has NO responsibility for extraction — it only validates
    values that were already extracted by the Parser layer.

TH:
    ตรวจสอบว่า: excl_vat * 1.07 ≈ incl_vat
    ค่าความคลาดเคลื่อน: ±0.05 (ความแตกต่างสัมบูรณ์)

    หากการตรวจสอบล้มเหลว (และฟิลด์ไม่ใช่ None) ต้องบันทึก WARNING
    ผ่าน application logger (จาก src/utils/logger.py)

    โมดูลนี้ไม่มีหน้าที่ในการดึงข้อมูล — ตรวจสอบเฉพาะค่า
    ที่ถูกดึงมาแล้วโดย Parser layer เท่านั้น

Constants:
    VAT_RATE (float): 0.07
    VAT_TOLERANCE (float): 0.05
"""

from __future__ import annotations

from typing import Optional


VAT_RATE: float = 0.07
VAT_TOLERANCE: float = 0.05


class VatValidator:
    """
    Validates VAT arithmetic consistency.

    EN: Stateless. All methods are pure functions on numeric inputs.
    TH: ไม่มี state ทุกเมธอดเป็น pure function รับ input เป็นตัวเลข
    """

    def validate(
        self,
        filename: str,
        excl_vat: Optional[float],
        vat_7pct: Optional[float],
        incl_vat: Optional[float],
    ) -> bool:
        """
        Validate that excl_vat * 1.07 ≈ incl_vat within tolerance.

        EN:
            Returns True immediately (no warning) if any of the three
            values is None — cannot validate incomplete data.
            Computes: expected_incl = excl_vat * (1 + VAT_RATE)
            Checks:   abs(expected_incl - incl_vat) <= VAT_TOLERANCE
            If check fails: logs a WARNING with filename and the discrepancy.

        TH:
            คืนค่า True ทันที (ไม่มีคำเตือน) หากค่าใดใน 3 ค่าเป็น None
            — ไม่สามารถตรวจสอบข้อมูลที่ไม่ครบถ้วนได้
            คำนวณ: expected_incl = excl_vat * (1 + VAT_RATE)
            ตรวจสอบ: abs(expected_incl - incl_vat) <= VAT_TOLERANCE
            หากตรวจสอบล้มเหลว: บันทึก WARNING พร้อม filename และความแตกต่าง

        Args:
            filename (str): Source filename for log context.
            excl_vat (Optional[float]): Amount excluding VAT.
            vat_7pct (Optional[float]): VAT amount (used for logging context only).
            incl_vat (Optional[float]): Amount including VAT.

        Returns:
            bool: True if valid or if any field is None; False if mismatch.
        """
        from src.utils.logger import get_logger

        # Cannot validate incomplete data — skip silently
        if excl_vat is None or vat_7pct is None or incl_vat is None:
            return True

        expected_incl = self.compute_expected_incl_vat(excl_vat)
        difference = abs(expected_incl - incl_vat)

        if difference > VAT_TOLERANCE:
            logger = get_logger()
            logger.warning(
                f"{filename} — VAT mismatch: expected {expected_incl:.2f}, got {incl_vat:.2f}"
            )
            return False

        return True

    def compute_expected_incl_vat(self, excl_vat: float) -> float:
        """
        Compute expected incl_vat from excl_vat.

        EN: Returns excl_vat * (1 + VAT_RATE). Pure calculation, no side effects.
        TH: คืนค่า excl_vat * (1 + VAT_RATE) การคำนวณล้วนๆ ไม่มี side effects

        Args:
            excl_vat (float): Amount excluding VAT.

        Returns:
            float: Expected total including VAT.
        """
        return excl_vat * (1 + VAT_RATE)
