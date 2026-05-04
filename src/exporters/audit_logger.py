"""
src/exporters/audit_logger.py
==============================
Human-readable audit trail logging for submissions and approver decisions.

EN:
    Writes structured multi-line audit blocks to app.log via the application logger.
    Uses get_logger() from src/utils/logger.py — the same shared logger instance.
    Logs at INFO level — captured by the file handler, not shown on console.

    Two log methods:
      log_submission() — called by ExpensePipeline.run() after every submission
      log_decision()   — called by ExpensePipeline.record_decision() after every action

    This module does NOT write to CSV — that is handled by CsvExporter.

TH:
    เขียน audit blocks แบบ multi-line ที่มีโครงสร้างไปยัง app.log ผ่าน application logger
    ใช้ get_logger() จาก src/utils/logger.py — logger instance ที่ shared เดียวกัน
    Log ในระดับ INFO — ถูก capture โดย file handler ไม่แสดงบน console

    สองเมธอด log:
      log_submission() — เรียกโดย ExpensePipeline.run() หลังทุก submission
      log_decision()   — เรียกโดย ExpensePipeline.record_decision() หลังทุก action

    โมดูลนี้ไม่เขียนไปยัง CSV — นั่นจัดการโดย CsvExporter
"""

from __future__ import annotations

import logging
from pathlib import Path

from src.models.decision import AuditEntry
from src.utils.logger import get_logger


class AuditLogger:
    """
    Writes human-readable audit log entries for submissions and decisions.

    EN:
        Instantiated by ExpensePipeline with the path to app.log.
        Sets up the file handler on the shared application logger at __init__.
        Idempotent — does not add duplicate handlers if already attached.

    TH:
        สร้าง instance โดย ExpensePipeline พร้อม path ไปยัง app.log
        ตั้งค่า file handler บน application logger ที่ shared ขณะ __init__
        Idempotent — ไม่เพิ่ม handler ซ้ำหากแนบไว้แล้ว
    """

    def __init__(self, log_path: Path) -> None:
        """
        Initialize AuditLogger and attach file handler to the shared logger.

        EN:
            Calls get_logger() to obtain the shared application logger.
            Adds a FileHandler pointing to log_path if one is not already attached.
            Log level for the file handler: INFO.
            Creates parent directory of log_path if it does not exist.

        TH:
            เรียก get_logger() เพื่อรับ application logger ที่ shared
            เพิ่ม FileHandler ที่ชี้ไปยัง log_path หากยังไม่มีแนบ
            ระดับ log สำหรับ file handler: INFO
            สร้าง parent directory ของ log_path หากไม่มี

        Args:
            log_path (Path): Absolute path to app.log.
        """
        log_path.parent.mkdir(parents=True, exist_ok=True)
        self._logger = get_logger()

        # Attach file handler only if not already attached to avoid duplicates
        handler_paths = {
            getattr(h, "baseFilename", None)
            for h in self._logger.handlers
            if isinstance(h, logging.FileHandler)
        }
        resolved = str(log_path.resolve())
        if resolved not in handler_paths:
            file_handler = logging.FileHandler(log_path, encoding="utf-8")
            file_handler.setLevel(logging.INFO)
            file_handler.setFormatter(
                logging.Formatter("%(message)s")
            )
            self._logger.addHandler(file_handler)

    def log_submission(self, entry: AuditEntry) -> None:
        """
        Write a structured submission audit block to app.log.

        EN:
            Logs at INFO level via the shared application logger.
            Block format:
                [TIMESTAMP] SUBMISSION submission_id=<id>
                  employee=<name>  expense_type=<type>
                  claimed: receipt_number=<v> vendor=<v> date=<v> excl=<v> vat=<v> incl=<v>
                  ocr:     receipt_number=<v> vendor=<v> date=<v> excl=<v> vat=<v> incl=<v>
                  match:   receipt_number=<v> vendor=<v> date=<v> excl=<v> vat=<v> incl=<v>
                  rules_triggered: <comma-separated or "none">
                  status: <status_value>

        TH:
            Log ในระดับ INFO ผ่าน application logger ที่ shared
            รูปแบบ block ตามที่ระบุข้างต้น

        Args:
            entry (AuditEntry): The submission audit entry to log.

        Returns:
            None
        """
        s = entry.submission
        rules_text = s.rules_triggered if s.rules_triggered else "none"

        block = (
            f"[{s.timestamp}] SUBMISSION submission_id={s.submission_id}\n"
            f"  employee={s.employee_name}  expense_type={s.expense_type}\n"
            f"  claimed: receipt_number={s.claimed_receipt_number} "
            f"vendor={s.claimed_vendor} date={s.claimed_date} "
            f"excl={s.claimed_excl_vat:.2f} vat={s.claimed_vat_7pct:.2f} "
            f"incl={s.claimed_incl_vat:.2f}\n"
            f"  ocr:     receipt_number={s.ocr_receipt_number} "
            f"vendor={s.ocr_vendor} date={s.ocr_date} "
            f"excl={s.ocr_excl_vat} vat={s.ocr_vat_7pct} incl={s.ocr_incl_vat}\n"
            f"  match:   receipt_number={s.match_receipt_number} "
            f"vendor={s.match_vendor} date={s.match_date} "
            f"excl={s.match_excl_vat} vat={s.match_vat_7pct} incl={s.match_incl_vat}\n"
            f"  rules_triggered: {rules_text}\n"
            f"  status: {s.status.value}"
        )
        self._logger.info(block)

    def log_decision(self, entry: AuditEntry) -> None:
        """
        Write a structured approver decision audit block to app.log.

        EN:
            Logs at INFO level via the shared application logger.
            entry.decision must not be None (caller must ensure this).
            Block format:
                [TIMESTAMP] DECISION decision_id=<id>
                  submission_id=<id>
                  action=<approve|reject>
                  comment=<comment>

        TH:
            Log ในระดับ INFO ผ่าน application logger ที่ shared
            entry.decision ต้องไม่ใช่ None (caller ต้องตรวจสอบนี้)
            รูปแบบ block ตามที่ระบุข้างต้น

        Args:
            entry (AuditEntry): AuditEntry with a non-None decision field.

        Returns:
            None

        Raises:
            ValueError: If entry.decision is None.
        """
        if entry.decision is None:
            raise ValueError("AuditEntry.decision must not be None when calling log_decision()")

        d = entry.decision
        block = (
            f"[{d.timestamp}] DECISION decision_id={d.decision_id}\n"
            f"  submission_id={d.submission_id}\n"
            f"  action={d.action.value}\n"
            f"  comment={d.comment}"
        )
        self._logger.info(block)
