"""
src/exporters/csv_exporter.py
==============================
CSV persistence layer for submissions and approver decisions.

EN:
    Reads and writes submissions.csv and decisions.csv.
    Append-only for writes — existing rows are never modified.
    Creates files with headers if they do not exist.
    Provides join query: get_pending_submissions() returns all submissions
    that have no corresponding decision.

    Paths default to data/submissions.csv and data/decisions.csv relative
    to the working directory. The data/ directory is created at runtime if missing.

TH:
    อ่านและเขียน submissions.csv และ decisions.csv
    Append-only สำหรับการเขียน — ไม่มีการแก้ไข row ที่มีอยู่
    สร้างไฟล์พร้อม header หากไม่มี
    ให้ join query: get_pending_submissions() คืน submission ทั้งหมด
    ที่ยังไม่มี decision ที่สอดคล้อง

    Path ค่าเริ่มต้นเป็น data/submissions.csv และ data/decisions.csv
    สัมพันธ์กับ working directory ไดเรกทอรี data/ ถูกสร้างขณะ runtime หากไม่มี
"""

from __future__ import annotations

import csv
from pathlib import Path
from typing import ClassVar

from src.models.decision import ApproverDecision, AuditEntry, DecisionAction
from src.models.submission import ExpenseSubmission, SubmissionStatus


class CsvExporter:
    """
    Reads and writes expense submission and decision data to CSV files.

    EN:
        Stateless between calls — no in-memory cache.
        All reads go directly to disk; all writes append to disk.
        Creates parent directories and file headers automatically if missing.

    TH:
        ไม่มี state ระหว่างการเรียก — ไม่มี cache ใน memory
        การอ่านทั้งหมดไปที่ disk โดยตรง การเขียนทั้งหมด append ไปที่ disk
        สร้าง parent directories และ file headers โดยอัตโนมัติหากไม่มี
    """

    SUBMISSIONS_PATH: ClassVar[Path] = Path("data/submissions.csv")
    DECISIONS_PATH: ClassVar[Path] = Path("data/decisions.csv")

    SUBMISSION_FIELDNAMES: ClassVar[list[str]] = [
        "submission_id", "timestamp", "employee_name", "expense_type",
        "invoice_filename",
        "claimed_receipt_number", "claimed_vendor", "claimed_date",
        "claimed_excl_vat", "claimed_vat_7pct", "claimed_incl_vat",
        "ocr_receipt_number", "ocr_vendor", "ocr_date",
        "ocr_excl_vat", "ocr_vat_7pct", "ocr_incl_vat",
        "match_receipt_number", "match_vendor", "match_date",
        "match_excl_vat", "match_vat_7pct", "match_incl_vat",
        "rules_triggered", "status",
    ]

    DECISION_FIELDNAMES: ClassVar[list[str]] = [
        "decision_id", "submission_id", "timestamp", "action", "comment",
    ]

    def save_submission(self, submission: ExpenseSubmission) -> None:
        """
        Append one submission row to submissions.csv.

        EN:
            Creates data/submissions.csv with header row if the file does not exist.
            Creates data/ directory if it does not exist.
            Appends exactly one row — never modifies existing rows.
            None values are written as empty string "".
            Bool values are written as "True" / "False".

        TH:
            สร้าง data/submissions.csv พร้อม header row หากไฟล์ไม่มี
            สร้าง data/ directory หากไม่มี
            Append หนึ่ง row เท่านั้น — ไม่แก้ไข row ที่มีอยู่
            ค่า None เขียนเป็น string ว่าง ""
            ค่า Bool เขียนเป็น "True" / "False"

        Args:
            submission (ExpenseSubmission): The submission to persist.

        Returns:
            None
        """
        self.SUBMISSIONS_PATH.parent.mkdir(parents=True, exist_ok=True)
        file_exists = self.SUBMISSIONS_PATH.exists()

        with self.SUBMISSIONS_PATH.open("a", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=self.SUBMISSION_FIELDNAMES)
            if not file_exists:
                writer.writeheader()
            writer.writerow(self._submission_to_row(submission))

    def save_decision(self, decision: ApproverDecision) -> None:
        """
        Append one decision row to decisions.csv.

        EN:
            Creates data/decisions.csv with header row if the file does not exist.
            Appends exactly one row — never modifies existing rows.

        TH:
            สร้าง data/decisions.csv พร้อม header row หากไฟล์ไม่มี
            Append หนึ่ง row เท่านั้น — ไม่แก้ไข row ที่มีอยู่

        Args:
            decision (ApproverDecision): The decision to persist.

        Returns:
            None
        """
        self.DECISIONS_PATH.parent.mkdir(parents=True, exist_ok=True)
        file_exists = self.DECISIONS_PATH.exists()

        with self.DECISIONS_PATH.open("a", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=self.DECISION_FIELDNAMES)
            if not file_exists:
                writer.writeheader()
            writer.writerow({
                "decision_id": decision.decision_id,
                "submission_id": decision.submission_id,
                "timestamp": decision.timestamp,
                "action": decision.action.value,
                "comment": decision.comment,
            })

    def load_submissions(self) -> list[ExpenseSubmission]:
        """
        Load all submissions from submissions.csv.

        EN:
            Returns empty list if submissions.csv does not exist.
            Parses each row back into an ExpenseSubmission dataclass.
            Empty string fields are converted back to None for Optional fields.
            Float fields are cast from str to float.
            Bool fields are parsed from "True"/"False" strings.

        TH:
            คืน list ว่างหาก submissions.csv ไม่มี
            Parse แต่ละ row กลับเป็น ExpenseSubmission dataclass
            ฟิลด์ string ว่างถูกแปลงกลับเป็น None สำหรับ Optional fields
            ฟิลด์ float ถูก cast จาก str เป็น float
            ฟิลด์ Bool ถูก parse จาก string "True"/"False"

        Returns:
            list[ExpenseSubmission]: All persisted submissions, in file order.
        """
        if not self.SUBMISSIONS_PATH.exists():
            return []

        submissions: list[ExpenseSubmission] = []
        with self.SUBMISSIONS_PATH.open("r", newline="", encoding="utf-8") as fh:
            reader = csv.DictReader(fh)
            for row in reader:
                submissions.append(self._row_to_submission(row))
        return submissions

    def load_decisions(self) -> list[ApproverDecision]:
        """
        Load all decisions from decisions.csv.

        EN:
            Returns empty list if decisions.csv does not exist.
            Parses each row back into an ApproverDecision dataclass.

        TH:
            คืน list ว่างหาก decisions.csv ไม่มี
            Parse แต่ละ row กลับเป็น ApproverDecision dataclass

        Returns:
            list[ApproverDecision]: All persisted decisions, in file order.
        """
        if not self.DECISIONS_PATH.exists():
            return []

        decisions: list[ApproverDecision] = []
        with self.DECISIONS_PATH.open("r", newline="", encoding="utf-8") as fh:
            reader = csv.DictReader(fh)
            for row in reader:
                decisions.append(ApproverDecision(
                    decision_id=row["decision_id"],
                    submission_id=row["submission_id"],
                    timestamp=row["timestamp"],
                    action=DecisionAction(row["action"]),
                    comment=row["comment"],
                ))
        return decisions

    def get_pending_submissions(self) -> list[AuditEntry]:
        """
        Return all submissions that have not yet received an approver decision.

        EN:
            Loads all submissions and all decisions.
            Builds a set of submission_ids that have a decision.
            Returns AuditEntry(submission=s, decision=None) for each submission
            whose submission_id is not in the decided set.
            Excludes REJECTED submissions (rejected at pipeline time, no approver action needed).

        TH:
            โหลด submission ทั้งหมดและ decision ทั้งหมด
            สร้าง set ของ submission_ids ที่มี decision
            คืน AuditEntry(submission=s, decision=None) สำหรับแต่ละ submission
            ที่ submission_id ไม่อยู่ใน decided set
            ยกเว้น submission ที่ REJECTED (ถูก reject ขณะ pipeline, ไม่ต้องการ approver action)

        Returns:
            list[AuditEntry]: Pending submissions without decisions, oldest first.
        """
        submissions = self.load_submissions()
        decisions = self.load_decisions()
        decided_ids = {d.submission_id for d in decisions}

        pending: list[AuditEntry] = []
        for sub in submissions:
            # Skip already-rejected submissions (no approver action needed)
            if sub.status == SubmissionStatus.REJECTED:
                continue
            if sub.submission_id not in decided_ids:
                pending.append(AuditEntry(submission=sub, decision=None))
        return pending

    def get_submission_ids(self) -> list[str]:
        """
        Return all claimed_receipt_numbers from submissions.csv.

        EN:
            Used by RulesEngine.evaluate() for duplicate invoice detection.
            Returns empty list if submissions.csv does not exist.
            Returns all values including REJECTED submissions — a duplicate check
            should catch re-submission of an already-rejected invoice.

        TH:
            ใช้โดย RulesEngine.evaluate() สำหรับตรวจสอบ invoice ซ้ำ
            คืน list ว่างหาก submissions.csv ไม่มี
            คืนค่าทั้งหมดรวมถึง REJECTED submissions — การตรวจสอบซ้ำ
            ควรจับการ re-submit ของ invoice ที่ถูก reject แล้ว

        Returns:
            list[str]: All claimed_receipt_number values in file order.
        """
        if not self.SUBMISSIONS_PATH.exists():
            return []

        receipt_numbers: list[str] = []
        with self.SUBMISSIONS_PATH.open("r", newline="", encoding="utf-8") as fh:
            reader = csv.DictReader(fh)
            for row in reader:
                receipt_numbers.append(row.get("claimed_receipt_number", ""))
        return receipt_numbers

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _submission_to_row(self, sub: ExpenseSubmission) -> dict:
        """Convert ExpenseSubmission to a CSV row dict.
        EN: Serializes all fields; None → ""; bool → "True"/"False".
        TH: แปลงทุกฟิลด์; None → ""; bool → "True"/"False"
        """
        def _v(val: object) -> str:
            if val is None:
                return ""
            if isinstance(val, bool):
                return str(val)
            if isinstance(val, SubmissionStatus):
                return val.value
            return str(val)

        return {
            "submission_id": sub.submission_id,
            "timestamp": sub.timestamp,
            "employee_name": sub.employee_name,
            "expense_type": sub.expense_type,
            "invoice_filename": sub.invoice_filename,
            "claimed_receipt_number": sub.claimed_receipt_number,
            "claimed_vendor": sub.claimed_vendor,
            "claimed_date": sub.claimed_date,
            "claimed_excl_vat": sub.claimed_excl_vat,
            "claimed_vat_7pct": sub.claimed_vat_7pct,
            "claimed_incl_vat": sub.claimed_incl_vat,
            "ocr_receipt_number": _v(sub.ocr_receipt_number),
            "ocr_vendor": _v(sub.ocr_vendor),
            "ocr_date": _v(sub.ocr_date),
            "ocr_excl_vat": _v(sub.ocr_excl_vat),
            "ocr_vat_7pct": _v(sub.ocr_vat_7pct),
            "ocr_incl_vat": _v(sub.ocr_incl_vat),
            "match_receipt_number": _v(sub.match_receipt_number),
            "match_vendor": _v(sub.match_vendor),
            "match_date": _v(sub.match_date),
            "match_excl_vat": _v(sub.match_excl_vat),
            "match_vat_7pct": _v(sub.match_vat_7pct),
            "match_incl_vat": _v(sub.match_incl_vat),
            "rules_triggered": sub.rules_triggered,
            "status": sub.status.value,
        }

    @staticmethod
    def _parse_optional_float(val: str) -> "float | None":
        """Parse "" as None, otherwise cast to float."""
        return None if val == "" else float(val)

    @staticmethod
    def _parse_optional_bool(val: str) -> "bool | None":
        """Parse "" as None, "True" as True, "False" as False."""
        if val == "":
            return None
        return val == "True"

    def _row_to_submission(self, row: dict) -> ExpenseSubmission:
        """Reconstruct ExpenseSubmission from a CSV row dict."""
        return ExpenseSubmission(
            submission_id=row["submission_id"],
            timestamp=row["timestamp"],
            employee_name=row["employee_name"],
            expense_type=row["expense_type"],
            invoice_filename=row["invoice_filename"],
            claimed_receipt_number=row["claimed_receipt_number"],
            claimed_vendor=row["claimed_vendor"],
            claimed_date=row["claimed_date"],
            claimed_excl_vat=float(row["claimed_excl_vat"]),
            claimed_vat_7pct=float(row["claimed_vat_7pct"]),
            claimed_incl_vat=float(row["claimed_incl_vat"]),
            ocr_receipt_number=row["ocr_receipt_number"] or None,
            ocr_vendor=row["ocr_vendor"] or None,
            ocr_date=row["ocr_date"] or None,
            ocr_excl_vat=self._parse_optional_float(row["ocr_excl_vat"]),
            ocr_vat_7pct=self._parse_optional_float(row["ocr_vat_7pct"]),
            ocr_incl_vat=self._parse_optional_float(row["ocr_incl_vat"]),
            match_receipt_number=self._parse_optional_bool(row["match_receipt_number"]),
            match_vendor=self._parse_optional_bool(row["match_vendor"]),
            match_date=self._parse_optional_bool(row["match_date"]),
            match_excl_vat=self._parse_optional_bool(row["match_excl_vat"]),
            match_vat_7pct=self._parse_optional_bool(row["match_vat_7pct"]),
            match_incl_vat=self._parse_optional_bool(row["match_incl_vat"]),
            rules_triggered=row["rules_triggered"],
            status=SubmissionStatus(row["status"]),
        )
