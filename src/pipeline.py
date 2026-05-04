"""
src/pipeline.py
===============
Orchestrator for the full expense submission and decision flow.

EN:
    ExpensePipeline is the single entry point for all business logic.
    app.py must not call OCR, reconciler, or rules engine directly.

    Two public methods:
      run()             — processes a new employee submission end-to-end
      record_decision() — processes an approver Approve/Reject action

    Neither method imports streamlit or performs any UI operations.
    All filesystem paths are created at __init__ time if missing.

TH:
    ExpensePipeline คือ entry point เดียวสำหรับ business logic ทั้งหมด
    app.py ต้องไม่เรียก OCR, reconciler หรือ rules engine โดยตรง

    สองเมธอด public:
      run()             — ประมวลผล employee submission ใหม่ตั้งแต่ต้นจนจบ
      record_decision() — ประมวลผล approver Approve/Reject action

    ทั้งสองเมธอดไม่ import streamlit หรือทำ UI operations ใดๆ
    Path filesystem ทั้งหมดถูกสร้างขณะ __init__ หากไม่มี
"""

from __future__ import annotations

import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from src.exporters.audit_logger import AuditLogger
from src.exporters.csv_exporter import CsvExporter
from src.models.decision import ApproverDecision, AuditEntry, DecisionAction
from src.models.submission import ExpenseSubmission, SubmissionStatus
from src.ocr.ocr_router import route_file
from src.parsers.reconciler import Reconciler
from src.rules.rules_engine import RulesEngine
from src.utils.file_handler import cleanup_upload, save_uploaded_file


class ExpensePipeline:
    """
    Orchestrates expense submission processing and approver decisions.

    EN:
        Stateless between run() calls — no submission data is held in memory.
        Instantiated once by app.py at Streamlit session start.
        All heavy dependencies (RulesEngine, CsvExporter, etc.) are created at __init__.

    TH:
        ไม่มี state ระหว่างการเรียก run() — ไม่มีข้อมูล submission เก็บใน memory
        สร้าง instance ครั้งเดียวโดย app.py เมื่อ Streamlit session เริ่ม
        dependencies หนักทั้งหมด (RulesEngine, CsvExporter ฯลฯ) ถูกสร้างขณะ __init__
    """

    def __init__(
        self,
        rules_path: Path = Path("src/rules/rules.json"),
        log_path: Path = Path("logs/app.log"),
    ) -> None:
        """
        Initialize pipeline with all dependencies.

        EN:
            Creates instances of: RulesEngine, CsvExporter, Reconciler, AuditLogger.
            Creates required runtime directories: data/, logs/, temp/uploads/.
            Raises RulesLoadError if rules.json cannot be loaded.

        TH:
            สร้าง instance ของ: RulesEngine, CsvExporter, Reconciler, AuditLogger
            สร้าง directories ที่ต้องการ: data/, logs/, temp/uploads/
            Raise RulesLoadError หาก rules.json โหลดไม่ได้

        Args:
            rules_path (Path): Path to rules.json. Defaults to src/rules/rules.json.
            log_path (Path): Path to app.log. Defaults to logs/app.log.

        Raises:
            RulesLoadError: If rules.json is missing or invalid.
        """
        # Create required runtime directories
        Path("data").mkdir(parents=True, exist_ok=True)
        Path("logs").mkdir(parents=True, exist_ok=True)
        Path("temp/uploads").mkdir(parents=True, exist_ok=True)

        self._rules_engine = RulesEngine(rules_path)
        self._csv_exporter = CsvExporter()
        self._reconciler = Reconciler()
        self._audit_logger = AuditLogger(log_path)

    @property
    def csv_exporter(self) -> CsvExporter:
        """Expose CsvExporter for approver queue access from app.py."""
        return self._csv_exporter

    def run(
        self,
        uploaded_file: Any,
        employee_name: str,
        expense_type: str,
        claimed_receipt_number: str,
        claimed_vendor: str,
        claimed_date: str,
        claimed_excl_vat: float,
        claimed_vat_7pct: float,
        claimed_incl_vat: float,
    ) -> AuditEntry:
        """
        Process a new expense submission end-to-end.

        EN:
            Step-by-step orchestration:
              1. Generate submission_id (UUID4) and timestamp (ISO 8601)
              2. Save uploaded_file to temp/uploads/ via file_handler.save_uploaded_file()
              3. Run OCR via ocr_router.route_file(temp_path) → InvoiceRecord
              4. Get merged rules via rules_engine.get_rules(expense_type)
              5. Build a preliminary ExpenseSubmission (OCR fields populated)
              6. Run reconciler.reconcile(submission, ocr_record, rules) → ReconciliationResult
              7. Get existing receipt numbers via csv_exporter.get_submission_ids()
              8. Evaluate rules via rules_engine.evaluate(...) → triggered_rules
              9. Determine status via rules_engine.determine_status(triggered_rules)
             10. Finalize ExpenseSubmission with match results, rules_triggered, status
             11. csv_exporter.save_submission(submission)
             12. Build AuditEntry(submission=submission, decision=None)
             13. audit_logger.log_submission(entry)
             14. If status == REJECTED: cleanup_upload(temp_path) immediately
                 Else: keep file for approver view (cleanup on record_decision)
             15. Return AuditEntry

            On GroqExtractionError:
              - All OCR fields set to None
              - "unreadable_invoice" will be triggered by rules engine
              - Continue pipeline (do not raise)

            On OcrRouterError:
              - Re-raise — unsupported file type is a hard error, not a submission

        TH:
            การ orchestrate ทีละขั้น:
              1. สร้าง submission_id (UUID4) และ timestamp (ISO 8601)
              2. บันทึก uploaded_file ไปยัง temp/uploads/ ผ่าน file_handler.save_uploaded_file()
              3. รัน OCR ผ่าน ocr_router.route_file(temp_path) → InvoiceRecord
              4. รับ merged rules ผ่าน rules_engine.get_rules(expense_type)
              5. สร้าง ExpenseSubmission เบื้องต้น (ฟิลด์ OCR populated)
              6. รัน reconciler.reconcile(...) → ReconciliationResult
              7. รับ receipt numbers ที่มีอยู่ผ่าน csv_exporter.get_submission_ids()
              8. ประเมินกฎผ่าน rules_engine.evaluate(...) → triggered_rules
              9. กำหนด status ผ่าน rules_engine.determine_status(triggered_rules)
             10. สรุป ExpenseSubmission พร้อมผล match, rules_triggered, status
             11. csv_exporter.save_submission(submission)
             12. สร้าง AuditEntry(submission=submission, decision=None)
             13. audit_logger.log_submission(entry)
             14. หาก status == REJECTED: cleanup_upload(temp_path) ทันที
                 มิฉะนั้น: เก็บไฟล์ไว้สำหรับ approver view (cleanup ขณะ record_decision)
             15. คืน AuditEntry

        Args:
            uploaded_file (Any): Streamlit UploadedFile object.
            employee_name (str): Employee's name as entered in the form.
            expense_type (str): Expense category (must be in supported_expense_types).
            claimed_receipt_number (str): Invoice number as entered.
            claimed_vendor (str): Vendor name as entered.
            claimed_date (str): Date as entered (any format).
            claimed_excl_vat (float): Amount excl. VAT as entered.
            claimed_vat_7pct (float): VAT amount as entered.
            claimed_incl_vat (float): Total incl. VAT as entered.

        Returns:
            AuditEntry: Completed submission entry for immediate UI rendering.

        Raises:
            OcrRouterError: If uploaded file has an unsupported extension.
        """
        from src.ocr.ocr_router import OcrRouterError

        # Step 1 — generate IDs
        submission_id = str(uuid.uuid4())
        timestamp = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")

        # Step 2 — save upload (OcrRouterError is a hard error — let it propagate)
        temp_path = save_uploaded_file(uploaded_file, submission_id)

        # Step 3 — OCR (GroqExtractionError → all OCR fields None, pipeline continues)
        ocr_record = None
        try:
            ocr_record = route_file(temp_path)
        except OcrRouterError:
            # Unsupported extension — clean up and re-raise
            cleanup_upload(temp_path)
            raise
        except Exception:
            # Any extraction failure → treat as unreadable
            from src.models.invoice import InvoiceRecord
            ocr_record = InvoiceRecord(filename=uploaded_file.name)

        # Step 4 — get merged rules for expense type
        rules = self._rules_engine.get_rules(expense_type)

        # Step 5 — build preliminary submission with OCR fields
        submission = ExpenseSubmission(
            submission_id=submission_id,
            timestamp=timestamp,
            employee_name=employee_name,
            expense_type=expense_type,
            invoice_filename=uploaded_file.name,
            claimed_receipt_number=claimed_receipt_number,
            claimed_vendor=claimed_vendor,
            claimed_date=claimed_date,
            claimed_excl_vat=claimed_excl_vat,
            claimed_vat_7pct=claimed_vat_7pct,
            claimed_incl_vat=claimed_incl_vat,
            ocr_receipt_number=ocr_record.receipt_number,
            ocr_vendor=ocr_record.vendor,
            ocr_date=ocr_record.date,
            ocr_excl_vat=ocr_record.excl_vat,
            ocr_vat_7pct=ocr_record.vat_7pct,
            ocr_incl_vat=ocr_record.incl_vat,
        )

        # Step 6 — reconcile
        reconciliation = self._reconciler.reconcile(submission, ocr_record, rules)

        # Step 7 — existing receipt numbers for duplicate check
        existing_receipt_numbers = self._csv_exporter.get_submission_ids()

        # Step 8 — evaluate rules
        triggered_rules = self._rules_engine.evaluate(
            submission, reconciliation, existing_receipt_numbers
        )

        # Step 9 — determine status
        status = self._rules_engine.determine_status(triggered_rules)

        # Step 10 — finalize submission
        submission.match_receipt_number = reconciliation.receipt_number.matched
        submission.match_vendor = reconciliation.vendor.matched
        submission.match_date = reconciliation.date.matched
        submission.match_excl_vat = reconciliation.excl_vat.matched
        submission.match_vat_7pct = reconciliation.vat_7pct.matched
        submission.match_incl_vat = reconciliation.incl_vat.matched
        submission.rules_triggered = ",".join(triggered_rules)
        submission.status = status

        # Step 11 — persist
        self._csv_exporter.save_submission(submission)

        # Step 12 — build audit entry
        entry = AuditEntry(submission=submission, decision=None)

        # Step 13 — log
        self._audit_logger.log_submission(entry)

        # Step 14 — cleanup if rejected (approver doesn't need the file)
        if status == SubmissionStatus.REJECTED:
            cleanup_upload(temp_path)

        # Step 15 — return
        return entry

    def record_decision(
        self,
        submission_id: str,
        action: DecisionAction,
        comment: str,
    ) -> AuditEntry:
        """
        Record an approver Approve or Reject decision.

        EN:
            Steps:
              1. Load submission from csv_exporter by submission_id
              2. Generate decision_id (UUID4) and timestamp
              3. Build ApproverDecision
              4. csv_exporter.save_decision(decision)
              5. Build AuditEntry(submission=submission, decision=decision)
              6. audit_logger.log_decision(entry)
              7. cleanup_upload for the submission's invoice file
              8. Return AuditEntry

        TH:
            ขั้นตอน:
              1. โหลด submission จาก csv_exporter โดย submission_id
              2. สร้าง decision_id (UUID4) และ timestamp
              3. สร้าง ApproverDecision
              4. csv_exporter.save_decision(decision)
              5. สร้าง AuditEntry(submission=submission, decision=decision)
              6. audit_logger.log_decision(entry)
              7. cleanup_upload สำหรับไฟล์ใบแจ้งหนี้ของ submission
              8. คืน AuditEntry

        Args:
            submission_id (str): UUID4 of the submission being decided.
            action (DecisionAction): APPROVE or REJECT.
            comment (str): Mandatory approver comment (UI ensures non-empty).

        Returns:
            AuditEntry: Updated entry with decision populated.

        Raises:
            ValueError: If submission_id is not found in submissions.csv.
        """
        # Step 1 — find the submission
        submissions = self._csv_exporter.load_submissions()
        submission = next(
            (s for s in submissions if s.submission_id == submission_id), None
        )
        if submission is None:
            raise ValueError(f"submission_id '{submission_id}' not found in submissions.csv")

        # Step 2 — generate decision IDs
        decision_id = str(uuid.uuid4())
        timestamp = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")

        # Step 3 — build decision
        decision = ApproverDecision(
            decision_id=decision_id,
            submission_id=submission_id,
            timestamp=timestamp,
            action=action,
            comment=comment,
        )

        # Step 4 — persist decision
        self._csv_exporter.save_decision(decision)

        # Step 5 — build audit entry
        entry = AuditEntry(submission=submission, decision=decision)

        # Step 6 — log decision
        self._audit_logger.log_decision(entry)

        # Step 7 — cleanup upload file
        from src.utils.file_handler import get_upload_path
        upload_path = get_upload_path(submission_id, submission.invoice_filename)
        cleanup_upload(upload_path)

        # Step 8 — return
        return entry
