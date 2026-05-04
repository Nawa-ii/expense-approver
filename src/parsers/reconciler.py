"""
src/parsers/reconciler.py
=========================
Field-by-field reconciliation of employee claimed values vs OCR-extracted values.

EN:
    Compares each of the 6 invoice fields using the appropriate match strategy:
      - receipt_number: exact string match
      - vendor:         fuzzy match via thefuzz.fuzz.ratio() >= threshold
      - date:           normalize both sides via DateNormalizer, then exact match
      - excl_vat:       float match within ±tolerance THB
      - vat_7pct:       float match within ±tolerance THB
      - incl_vat:       float match within ±tolerance THB

    Match result is None (not False) when the OCR field is None — the comparison
    is simply not possible. This distinction matters for rules evaluation.

    Thresholds are passed in via the `rules` dict (from RulesEngine.get_rules()).
    No hardcoded thresholds in this module.

TH:
    เปรียบเทียบแต่ละใน 6 ฟิลด์ใบแจ้งหนี้โดยใช้กลยุทธ์การจับคู่ที่เหมาะสม:
      - receipt_number: จับคู่ string แบบ exact
      - vendor:         fuzzy match ผ่าน thefuzz.fuzz.ratio() >= threshold
      - date:           normalize ทั้งสองด้านผ่าน DateNormalizer แล้วจับคู่แบบ exact
      - excl_vat:       จับคู่ float ภายใน ±tolerance THB
      - vat_7pct:       จับคู่ float ภายใน ±tolerance THB
      - incl_vat:       จับคู่ float ภายใน ±tolerance THB

    ผล match เป็น None (ไม่ใช่ False) เมื่อฟิลด์ OCR เป็น None — การเปรียบเทียบ
    เป็นไปไม่ได้ ความแตกต่างนี้มีความสำคัญสำหรับการประเมินกฎ

    Threshold ส่งผ่านทาง `rules` dict (จาก RulesEngine.get_rules())
    ไม่มี threshold แบบ hardcoded ในโมดูลนี้
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional

from src.models.invoice import InvoiceRecord
from src.models.submission import ExpenseSubmission
from src.parsers.date_normalizer import DateNormalizer


@dataclass
class FieldMatchResult:
    """
    Result of comparing one field between claimed and OCR values.

    EN:
        matched is None when OCR value was None — comparison was not possible.
        match_type describes which comparison strategy was used.

    TH:
        matched เป็น None เมื่อค่า OCR เป็น None — ไม่สามารถเปรียบเทียบได้
        match_type อธิบายกลยุทธ์การเปรียบเทียบที่ใช้

    Attributes:
        claimed (Any): Value as entered by the employee.
        ocr_value (Any): Value extracted by OCR. None if not found.
        matched (Optional[bool]): True/False if comparison was possible; None if ocr_value is None.
        match_type (str): One of: "exact", "fuzzy", "tolerance", "date".
    """
    claimed: Any
    ocr_value: Any
    matched: Optional[bool]
    match_type: str


@dataclass
class ReconciliationResult:
    """
    Aggregated field-by-field comparison result for one submission.

    EN:
        all_matched is True only when all 6 fields have matched=True.
        If any field has matched=False or matched=None, all_matched is False.
        Passed to RulesEngine.evaluate() for rule triggering.

    TH:
        all_matched เป็น True เฉพาะเมื่อทุก 6 ฟิลด์มี matched=True
        หากฟิลด์ใดมี matched=False หรือ matched=None, all_matched เป็น False
        ส่งไปยัง RulesEngine.evaluate() สำหรับการ trigger กฎ

    Attributes:
        receipt_number (FieldMatchResult): Match result for invoice/receipt number.
        vendor (FieldMatchResult): Match result for vendor name (fuzzy).
        date (FieldMatchResult): Match result for invoice date (after normalization).
        excl_vat (FieldMatchResult): Match result for amount excluding VAT.
        vat_7pct (FieldMatchResult): Match result for VAT amount.
        incl_vat (FieldMatchResult): Match result for total including VAT.
        all_matched (bool): True if and only if all 6 fields have matched=True.
    """
    receipt_number: FieldMatchResult
    vendor: FieldMatchResult
    date: FieldMatchResult
    excl_vat: FieldMatchResult
    vat_7pct: FieldMatchResult
    incl_vat: FieldMatchResult
    all_matched: bool


class Reconciler:
    """
    Compares employee-claimed invoice values against OCR-extracted values.

    EN:
        Stateless. Each call to reconcile() is independent.
        Uses DateNormalizer for date comparison.
        Uses thefuzz.fuzz.ratio() for vendor fuzzy matching.
        All thresholds come from the `rules` dict argument — never hardcoded.

    TH:
        ไม่มี state แต่ละการเรียก reconcile() ทำงานอิสระ
        ใช้ DateNormalizer สำหรับเปรียบเทียบวันที่
        ใช้ thefuzz.fuzz.ratio() สำหรับ fuzzy matching ชื่อผู้ขาย
        Threshold ทั้งหมดมาจาก argument `rules` dict — ไม่ hardcoded
    """

    def reconcile(
        self,
        submission: ExpenseSubmission,
        ocr: InvoiceRecord,
        rules: dict,
    ) -> ReconciliationResult:
        """
        Compare all 6 fields between submission claimed values and OCR record.

        EN:
            Reads fuzzy_match_threshold and amount_tolerance_thb from rules dict.
            Calls the appropriate private match method for each field.
            Assembles and returns a ReconciliationResult with all_matched computed.

        TH:
            อ่าน fuzzy_match_threshold และ amount_tolerance_thb จาก rules dict
            เรียกเมธอด match ส่วนตัวที่เหมาะสมสำหรับแต่ละฟิลด์
            ประกอบและคืน ReconciliationResult พร้อม all_matched ที่คำนวณแล้ว

        Args:
            submission (ExpenseSubmission): Submission with employee-claimed values.
            ocr (InvoiceRecord): OCR-extracted values (may have None fields).
            rules (dict): Merged rules dict from RulesEngine.get_rules().
                          Must contain keys: fuzzy_match_threshold, amount_tolerance_thb.

        Returns:
            ReconciliationResult: Field-by-field match results with all_matched flag.
        """
        threshold = rules["fuzzy_match_threshold"]
        tolerance = rules["amount_tolerance_thb"]

        receipt_result = self._match_exact(
            submission.claimed_receipt_number, ocr.receipt_number
        )
        vendor_result = self._match_fuzzy(
            submission.claimed_vendor, ocr.vendor, threshold
        )
        date_result = self._match_date(submission.claimed_date, ocr.date)
        excl_vat_result = self._match_amount(
            submission.claimed_excl_vat, ocr.excl_vat, tolerance
        )
        vat_7pct_result = self._match_amount(
            submission.claimed_vat_7pct, ocr.vat_7pct, tolerance
        )
        incl_vat_result = self._match_amount(
            submission.claimed_incl_vat, ocr.incl_vat, tolerance
        )

        all_fields = [
            receipt_result, vendor_result, date_result,
            excl_vat_result, vat_7pct_result, incl_vat_result,
        ]
        all_matched = all(f.matched is True for f in all_fields)

        return ReconciliationResult(
            receipt_number=receipt_result,
            vendor=vendor_result,
            date=date_result,
            excl_vat=excl_vat_result,
            vat_7pct=vat_7pct_result,
            incl_vat=incl_vat_result,
            all_matched=all_matched,
        )

    def _match_exact(
        self,
        claimed: str,
        ocr_value: Optional[str],
    ) -> FieldMatchResult:
        """
        Compare claimed and OCR strings for exact equality (case-insensitive, stripped).

        EN:
            Returns matched=None if ocr_value is None.
            Strips and lowercases both sides before comparison.
            match_type is always "exact".

        TH:
            คืนค่า matched=None หาก ocr_value เป็น None
            ลบ whitespace และแปลงเป็น lowercase ทั้งสองด้านก่อนเปรียบเทียบ
            match_type เป็น "exact" เสมอ

        Args:
            claimed (str): Value as entered by employee.
            ocr_value (Optional[str]): Value extracted by OCR.

        Returns:
            FieldMatchResult: With match_type="exact".
        """
        if ocr_value is None:
            return FieldMatchResult(
                claimed=claimed, ocr_value=None, matched=None, match_type="exact"
            )
        matched = claimed.strip().lower() == ocr_value.strip().lower()
        return FieldMatchResult(
            claimed=claimed, ocr_value=ocr_value, matched=matched, match_type="exact"
        )

    def _match_fuzzy(
        self,
        claimed: str,
        ocr_value: Optional[str],
        threshold: int,
    ) -> FieldMatchResult:
        """
        Compare claimed and OCR strings using thefuzz.fuzz.ratio().

        EN:
            Returns matched=None if ocr_value is None.
            Uses fuzz.ratio() — direct string similarity (0–100 score).
            matched=True if score >= threshold.
            match_type is always "fuzzy".

        TH:
            คืนค่า matched=None หาก ocr_value เป็น None
            ใช้ fuzz.ratio() — ความคล้ายของ string โดยตรง (คะแนน 0–100)
            matched=True หาก score >= threshold
            match_type เป็น "fuzzy" เสมอ

        Args:
            claimed (str): Vendor name as entered by employee.
            ocr_value (Optional[str]): Vendor name extracted by OCR.
            threshold (int): Minimum similarity score (from rules.json).

        Returns:
            FieldMatchResult: With match_type="fuzzy".
        """
        if ocr_value is None:
            return FieldMatchResult(
                claimed=claimed, ocr_value=None, matched=None, match_type="fuzzy"
            )
        from thefuzz import fuzz  # local import keeps module importable without thefuzz at parse time
        score = fuzz.ratio(claimed.strip(), ocr_value.strip())
        matched = score >= threshold
        return FieldMatchResult(
            claimed=claimed, ocr_value=ocr_value, matched=matched, match_type="fuzzy"
        )

    def _match_amount(
        self,
        claimed: float,
        ocr_value: Optional[float],
        tolerance: float,
    ) -> FieldMatchResult:
        """
        Compare claimed and OCR float amounts within an absolute tolerance.

        EN:
            Returns matched=None if ocr_value is None.
            matched=True if abs(claimed - ocr_value) <= tolerance.
            match_type is always "tolerance".

        TH:
            คืนค่า matched=None หาก ocr_value เป็น None
            matched=True หาก abs(claimed - ocr_value) <= tolerance
            match_type เป็น "tolerance" เสมอ

        Args:
            claimed (float): Amount as entered by employee.
            ocr_value (Optional[float]): Amount extracted by OCR.
            tolerance (float): Maximum allowed absolute difference (from rules.json).

        Returns:
            FieldMatchResult: With match_type="tolerance".
        """
        if ocr_value is None:
            return FieldMatchResult(
                claimed=claimed, ocr_value=None, matched=None, match_type="tolerance"
            )
        matched = abs(claimed - ocr_value) <= tolerance
        return FieldMatchResult(
            claimed=claimed, ocr_value=ocr_value, matched=matched, match_type="tolerance"
        )

    def _match_date(
        self,
        claimed: str,
        ocr_value: Optional[str],
    ) -> FieldMatchResult:
        """
        Normalize both date strings to DD/MM/YYYY CE then compare for exact match.

        EN:
            Returns matched=None if ocr_value is None.
            Uses DateNormalizer.normalize() on both claimed and ocr_value.
            If normalization of claimed fails (returns None), matched=False.
            Compares normalized strings for exact equality.
            match_type is always "date".

        TH:
            คืนค่า matched=None หาก ocr_value เป็น None
            ใช้ DateNormalizer.normalize() กับทั้ง claimed และ ocr_value
            หาก normalization ของ claimed ล้มเหลว (คืน None), matched=False
            เปรียบเทียบ string ที่ normalize แล้วเพื่อ exact match
            match_type เป็น "date" เสมอ

        Args:
            claimed (str): Date string as entered by employee.
            ocr_value (Optional[str]): Date string extracted by OCR.

        Returns:
            FieldMatchResult: With match_type="date".
        """
        if ocr_value is None:
            return FieldMatchResult(
                claimed=claimed, ocr_value=None, matched=None, match_type="date"
            )
        normalizer = DateNormalizer()
        norm_claimed = normalizer.normalize(claimed)
        norm_ocr = normalizer.normalize(ocr_value)
        if norm_claimed is None:
            # Cannot normalize claimed date — treat as mismatch
            return FieldMatchResult(
                claimed=claimed, ocr_value=ocr_value, matched=False, match_type="date"
            )
        matched = norm_claimed == norm_ocr
        return FieldMatchResult(
            claimed=claimed, ocr_value=ocr_value, matched=matched, match_type="date"
        )
