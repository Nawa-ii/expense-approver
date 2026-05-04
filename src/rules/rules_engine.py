"""
src/rules/rules_engine.py
=========================
Business rules loader and evaluation engine.

EN:
    Loads rules.json and applies global rules + per-expense-type overrides.
    Evaluates all configured rules against a submission and its reconciliation result.
    Returns a list of triggered rule names and a routing SubmissionStatus.

    Rule evaluation order:
    1. Global rules (from rules.json["global"])
    2. Type-specific overrides (from rules.json["type_rules"][expense_type]) if present

    Type rules override global rules for the same key. Type rules cannot introduce
    new rule types — only override threshold values.

TH:
    โหลด rules.json และใช้ global rules + overrides ตามประเภทค่าใช้จ่าย
    ประเมินกฎที่กำหนดไว้ทั้งหมดกับ submission และผล reconciliation
    คืนรายชื่อกฎที่ triggered และ SubmissionStatus สำหรับ routing

    ลำดับการประเมินกฎ:
    1. Global rules (จาก rules.json["global"])
    2. Type-specific overrides (จาก rules.json["type_rules"][expense_type]) หากมี

    Type rules override global rules สำหรับ key เดียวกัน Type rules ไม่สามารถ
    เพิ่มประเภทกฎใหม่ได้ — override เฉพาะค่า threshold เท่านั้น
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Optional

from src.models.submission import ExpenseSubmission, SubmissionStatus
from src.parsers.reconciler import ReconciliationResult


class RulesLoadError(Exception):
    """
    Raised when rules.json cannot be loaded or parsed.

    EN: Caught by ExpensePipeline — surfaces as a configuration error in app.py.
    TH: ถูก catch โดย ExpensePipeline — แสดงเป็น configuration error ใน app.py
    """
    pass


def load_rules(rules_path: Path) -> dict:
    """
    Load and parse rules.json from disk.

    EN:
        Reads the file at rules_path and parses it as JSON.
        Returns the full parsed dict (both "global" and "type_rules" sections).
        Raises RulesLoadError if the file is missing or contains invalid JSON.

    TH:
        อ่านไฟล์ที่ rules_path และ parse เป็น JSON
        คืน dict ที่ parse แล้วทั้งหมด (ทั้งส่วน "global" และ "type_rules")
        Raise RulesLoadError หากไฟล์หายไปหรือมี JSON ที่ไม่ถูกต้อง

    Args:
        rules_path (Path): Absolute path to rules.json.

    Returns:
        dict: Full parsed rules configuration.

    Raises:
        RulesLoadError: If file is missing, unreadable, or not valid JSON.
    """
    try:
        with rules_path.open("r", encoding="utf-8") as fh:
            return json.load(fh)
    except FileNotFoundError:
        raise RulesLoadError(f"rules.json not found at: {rules_path}")
    except json.JSONDecodeError as exc:
        raise RulesLoadError(f"rules.json contains invalid JSON: {exc}")


class RulesEngine:
    """
    Loads and evaluates business rules for expense submissions.

    EN:
        Instantiated once by ExpensePipeline with the path to rules.json.
        Rules are loaded at __init__ time and cached for the lifetime of the instance.
        Stateless between evaluate() calls — no submission state is held.

    TH:
        สร้าง instance ครั้งเดียวโดย ExpensePipeline พร้อม path ไปยัง rules.json
        กฎถูกโหลดขณะ __init__ และ cache ตลอด lifetime ของ instance
        ไม่มี state ระหว่างการเรียก evaluate() — ไม่มี submission state ถูกเก็บ
    """

    def __init__(self, rules_path: Path) -> None:
        """
        Initialize RulesEngine by loading rules.json.

        EN:
            Calls load_rules(rules_path) and stores the result.
            Raises RulesLoadError (propagated from load_rules) if file is invalid.

        TH:
            เรียก load_rules(rules_path) และเก็บผลลัพธ์
            Raise RulesLoadError (propagated จาก load_rules) หากไฟล์ไม่ถูกต้อง

        Args:
            rules_path (Path): Absolute path to rules.json.

        Raises:
            RulesLoadError: If rules.json cannot be loaded or parsed.
        """
        self._raw_rules: dict = load_rules(rules_path)

    def get_rules(self, expense_type: str) -> dict:
        """
        Return merged rules dict for the given expense type.

        EN:
            Starts with a copy of rules.json["global"].
            If expense_type exists in rules.json["type_rules"], merges those overrides
            on top (type rules win for any key they share with global rules).
            Returns the merged dict — caller uses it for all threshold lookups.

        TH:
            เริ่มจาก copy ของ rules.json["global"]
            หาก expense_type มีอยู่ใน rules.json["type_rules"] ให้ merge overrides
            เหล่านั้นไว้ด้านบน (type rules ชนะสำหรับ key ที่ share กับ global rules)
            คืน dict ที่ merge แล้ว — caller ใช้สำหรับการค้นหา threshold ทั้งหมด

        Args:
            expense_type (str): Expense category (e.g. "travel", "meal").

        Returns:
            dict: Global rules merged with type-specific overrides.
        """
        merged = dict(self._raw_rules.get("global", {}))
        type_rules = self._raw_rules.get("type_rules", {}).get(expense_type, {})
        # Filter out _comment keys — only real threshold keys may override
        for key, value in type_rules.items():
            if not key.startswith("_"):
                merged[key] = value
        return merged

    def evaluate(
        self,
        submission: ExpenseSubmission,
        reconciliation: ReconciliationResult,
        existing_receipt_numbers: list[str],
    ) -> list[str]:
        """
        Evaluate all business rules and return a list of triggered rule names.

        EN:
            Loads merged rules via get_rules(submission.expense_type).
            Evaluates each rule in this order:
              1. "unreadable_invoice"  — all 6 OCR fields are None
              2. "duplicate_invoice"   — claimed_receipt_number in existing_receipt_numbers
              3. "all_fields_match"    — reconciliation.all_matched is True
              4. "field_mismatch"      — any field has matched=False
              5. "old_receipt"         — parsed date older than receipt_age_limit_days
              6. "high_amount"         — claimed_incl_vat > amount_limit_thb
              7. "high_uncertainty"    — ocr confidence < confidence_threshold (DORMANT)

            Rules 1 and 2 are rejection rules — if triggered, evaluation continues
            but determine_status() will return REJECTED regardless.
            Rules 3 and 4 are mutually exclusive: only one will be triggered.
            Rules 5 and 6 are additive — can both trigger alongside mismatch rules.
            Rule 7 is dormant — coded but never returns True (confidence is always None).

        TH:
            โหลด merged rules ผ่าน get_rules(submission.expense_type)
            ประเมินแต่ละกฎตามลำดับนี้:
              1. "unreadable_invoice"  — ทุก 6 ฟิลด์ OCR เป็น None
              2. "duplicate_invoice"   — claimed_receipt_number อยู่ใน existing_receipt_numbers
              3. "all_fields_match"    — reconciliation.all_matched เป็น True
              4. "field_mismatch"      — ฟิลด์ใดมี matched=False
              5. "old_receipt"         — วันที่ที่ parse แล้วเก่ากว่า receipt_age_limit_days
              6. "high_amount"         — claimed_incl_vat > amount_limit_thb
              7. "high_uncertainty"    — ความเชื่อมั่น OCR < confidence_threshold (DORMANT)

            กฎ 1 และ 2 เป็น rejection rules — หาก triggered การประเมินยังคงดำเนินต่อ
            แต่ determine_status() จะคืน REJECTED ไม่ว่ากรณีใด
            กฎ 3 และ 4 ไม่ซ้ำกัน: มีเพียงอันเดียวที่จะถูก trigger
            กฎ 5 และ 6 เป็น additive — ทั้งคู่สามารถ trigger พร้อมกับกฎ mismatch
            กฎ 7 dormant — code แล้วแต่ไม่คืน True (confidence เป็น None เสมอ)

        Args:
            submission (ExpenseSubmission): The submission to evaluate.
            reconciliation (ReconciliationResult): Field match results from Reconciler.
            existing_receipt_numbers (list[str]): All claimed_receipt_numbers in
                                                   submissions.csv (for duplicate check).

        Returns:
            list[str]: Names of all triggered rules, in evaluation order.
        """
        rules = self.get_rules(submission.expense_type)
        triggered: list[str] = []

        # 1. unreadable_invoice — all 6 OCR fields are None
        ocr_fields = [
            submission.ocr_receipt_number, submission.ocr_vendor, submission.ocr_date,
            submission.ocr_excl_vat, submission.ocr_vat_7pct, submission.ocr_incl_vat,
        ]
        if all(f is None for f in ocr_fields):
            triggered.append("unreadable_invoice")

        # 2. duplicate_invoice — claimed_receipt_number already in submissions
        if submission.claimed_receipt_number in existing_receipt_numbers:
            triggered.append("duplicate_invoice")

        # 3. all_fields_match / 4. field_mismatch (mutually exclusive)
        if reconciliation.all_matched:
            triggered.append("all_fields_match")
        else:
            fields = [
                reconciliation.receipt_number, reconciliation.vendor,
                reconciliation.date, reconciliation.excl_vat,
                reconciliation.vat_7pct, reconciliation.incl_vat,
            ]
            if any(f.matched is False for f in fields):
                triggered.append("field_mismatch")

        # 5. old_receipt — parsed date older than receipt_age_limit_days
        age_limit = rules.get("receipt_age_limit_days", 365)
        try:
            from src.parsers.date_normalizer import DateNormalizer
            normalizer = DateNormalizer()
            norm_date = normalizer.normalize(submission.claimed_date)
            if norm_date is not None:
                day, month, year = (int(p) for p in norm_date.split("/"))
                invoice_date = datetime(year, month, day)
                age_days = (datetime.now() - invoice_date).days
                if age_days > age_limit:
                    triggered.append("old_receipt")
        except Exception:
            pass  # Cannot parse date — skip rule silently

        # 6. high_amount — claimed_incl_vat exceeds limit
        amount_limit = rules.get("amount_limit_thb", 50000)
        if submission.claimed_incl_vat > amount_limit:
            triggered.append("high_amount")

        # 7. high_uncertainty — DORMANT (Groq returns no confidence score)
        # confidence_threshold = rules.get("confidence_threshold", 0.80)
        # if submission.ocr_confidence is not None and submission.ocr_confidence < confidence_threshold:
        #     triggered.append("high_uncertainty")

        return triggered

    def determine_status(self, triggered_rules: list[str]) -> SubmissionStatus:
        """
        Determine the routing status from the list of triggered rule names.

        EN:
            Priority order (first match wins):
              1. REJECTED         — if "duplicate_invoice" or "unreadable_invoice" in triggered
              2. PENDING_APPROVAL — if "all_fields_match" in triggered (no rejection rules)
              3. PENDING_REVIEW   — all other cases (mismatch, old_receipt, high_amount, etc.)

        TH:
            ลำดับความสำคัญ (จับคู่แรกชนะ):
              1. REJECTED         — หาก "duplicate_invoice" หรือ "unreadable_invoice" ใน triggered
              2. PENDING_APPROVAL — หาก "all_fields_match" ใน triggered (ไม่มี rejection rules)
              3. PENDING_REVIEW   — กรณีอื่นทั้งหมด (mismatch, old_receipt, high_amount ฯลฯ)

        Args:
            triggered_rules (list[str]): Output of evaluate().

        Returns:
            SubmissionStatus: The routing outcome for this submission.
        """
        rejection_rules = {"duplicate_invoice", "unreadable_invoice"}
        if any(r in triggered_rules for r in rejection_rules):
            return SubmissionStatus.REJECTED
        if "all_fields_match" in triggered_rules:
            return SubmissionStatus.PENDING_APPROVAL
        return SubmissionStatus.PENDING_REVIEW
