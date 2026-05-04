"""
src/parsers/date_normalizer.py
==============================
Date string normalization with Thai Buddhist Era (BE) to Common Era (CE)
conversion.

EN:
    Accepts raw date strings found by FieldExtractor and returns a
    normalized DD/MM/YYYY CE string.

    Buddhist Era (BE) conversion rules:
    - Full year: if year > 2100 → subtract 543
      Example: 2568 → 2025
    - Short year: if year < 100 → add 2500, then subtract 543
      Example: 68 → 2568 → 2025

    Input formats to support:
    - DD/MM/YYYY   (with / separator)
    - DD-MM-YYYY   (with - separator)
    - D/M/YYYY     (single digit day/month)
    - DD/MM/YY     (two-digit year, treated as short BE year if < 100)

TH:
    รับ raw date strings ที่พบโดย FieldExtractor และคืน
    normalized DD/MM/YYYY CE string

    กฎการแปลงปี พ.ศ. เป็น ค.ศ.:
    - ปีเต็ม: ถ้าปี > 2100 → ลบ 543
      ตัวอย่าง: 2568 → 2025
    - ปีย่อ: ถ้าปี < 100 → บวก 2500 แล้วลบ 543
      ตัวอย่าง: 68 → 2568 → 2025

    รูปแบบ input ที่รองรับ:
    - DD/MM/YYYY   (ตัวคั่น /)
    - DD-MM-YYYY   (ตัวคั่น -)
    - D/M/YYYY     (วัน/เดือนหลักเดียว)
    - DD/MM/YY     (ปีสองหลัก ถือว่าเป็นปี พ.ศ. ย่อหากน้อยกว่า 100)
"""

from __future__ import annotations

from typing import Optional


class DateNormalizer:
    """
    Converts raw date strings to normalized DD/MM/YYYY CE format.

    EN:
        Stateless class. All methods are effectively pure functions.
        Does not perform any I/O or logging.

    TH:
        คลาสไม่มี state ทุกเมธอดทำงานเหมือน pure function
        ไม่ทำ I/O หรือ logging ใดๆ
    """

    def normalize(self, raw_date: str) -> Optional[str]:
        """
        Normalize a raw date string to DD/MM/YYYY CE format.

        EN:
            Entry point for all date normalization.
            Delegates to _parse_date_parts(), then _convert_year().
            Returns None if the raw_date cannot be parsed into a valid date.
            Does NOT raise exceptions — returns None on any failure.

        TH:
            Entry point สำหรับการ normalize วันที่ทั้งหมด
            มอบหมายให้ _parse_date_parts() จากนั้น _convert_year()
            คืนค่า None หาก raw_date ไม่สามารถ parse เป็นวันที่ที่ถูกต้องได้
            ไม่ raise exceptions — คืนค่า None เมื่อเกิดข้อผิดพลาดใดๆ

        Args:
            raw_date (str): Raw date string from FieldExtractor.
                            Examples: "15/04/2568", "15-04-68", "3/1/2025"

        Returns:
            Optional[str]: Normalized date string "DD/MM/YYYY" in CE, or None.
        """
        try:
            parts = self._parse_date_parts(raw_date)
            if parts is None:
                return None
            day, month, year = parts
            ce_year = self._convert_year(year)
            # Basic sanity check for valid date components
            if not (1 <= month <= 12 and 1 <= day <= 31):
                return None
            return f"{day:02d}/{month:02d}/{ce_year}"
        except Exception:
            return None

    def _parse_date_parts(self, raw_date: str) -> Optional[tuple[int, int, int]]:
        """
        Parse a raw date string into (day, month, year) integer parts.

        EN:
            Handles both / and - as separators.
            Handles 1 or 2 digit day/month.
            Does not perform year conversion — returns raw year as found.
            Returns None if parsing fails.

        TH:
            จัดการทั้ง / และ - เป็น separator
            จัดการวัน/เดือน 1 หรือ 2 หลัก
            ไม่ทำการแปลงปี — คืนค่าปีดิบตามที่พบ
            คืนค่า None หาก parsing ล้มเหลว

        Args:
            raw_date (str): Raw date string.

        Returns:
            Optional[tuple[int, int, int]]: (day, month, year) or None.
        """
        import re
        # Match D/M/YY, D/M/YYYY, DD/MM/YY, DD/MM/YYYY with / or - separator
        pattern = r'^(\d{1,2})[/\-](\d{1,2})[/\-](\d{2,4})$'
        match = re.match(pattern, raw_date.strip())
        if not match:
            return None
        try:
            day = int(match.group(1))
            month = int(match.group(2))
            year = int(match.group(3))
            return (day, month, year)
        except ValueError:
            return None

    def _convert_year(self, year: int) -> int:
        """
        Convert a potentially Buddhist Era year to Common Era.

        EN:
            Rules:
            - year > 2100 → subtract 543  (full BE year)
            - year < 100  → add 2500, then subtract 543  (short BE year)
            - otherwise   → return year unchanged  (already CE)

        TH:
            กฎ:
            - ปี > 2100 → ลบ 543  (ปี พ.ศ. เต็ม)
            - ปี < 100  → บวก 2500 แล้วลบ 543  (ปี พ.ศ. ย่อ)
            - อื่นๆ     → คืนค่าปีโดยไม่เปลี่ยนแปลง  (เป็น ค.ศ. แล้ว)

        Args:
            year (int): Raw year integer from _parse_date_parts.

        Returns:
            int: Common Era year.
        """
        if year > 2100:
            # Full Buddhist Era year, e.g. 2568 → 2025
            return year - 543
        elif year < 100:
            # Short Buddhist Era year, e.g. 68 → 2568 → 2025
            return (year + 2500) - 543
        else:
            # Already Common Era year
            return year
