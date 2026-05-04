"""
tests/test_pipeline.py
======================
Integration tests for src/pipeline.py

All GroqClient.extract() calls are mocked — no real API calls.
"""

import io
import pytest
from pathlib import Path
from unittest.mock import MagicMock, patch, PropertyMock

from src.models.decision import DecisionAction
from src.models.invoice import InvoiceRecord, ProcessingStatus
from src.models.submission import SubmissionStatus
from src.ocr.ocr_router import OcrRouterError
from src.pipeline import ExpensePipeline
from src.rules.rules_engine import RulesLoadError


# ---------------------------------------------------------------------------
# Helpers / Fixtures
# ---------------------------------------------------------------------------

RULES_PATH = Path("src/rules/rules.json")


def _make_uploaded_file(name: str = "invoice.png", content: bytes = b"fakebytes") -> MagicMock:
    """Simulate a Streamlit UploadedFile."""
    uf = MagicMock()
    uf.name = name
    uf.read.return_value = content
    uf.type = "image/png"
    return uf


def _clean_ocr() -> InvoiceRecord:
    return InvoiceRecord(
        filename="invoice.png",
        receipt_number="INV-001",
        vendor="Acme Corp",
        date="01/05/2026",
        excl_vat=1000.0,
        vat_7pct=70.0,
        incl_vat=1070.0,
        status=ProcessingStatus.SUCCESS,
    )


@pytest.fixture
def pipeline(tmp_path):
    """ExpensePipeline with all paths redirected to tmp_path."""
    log_path = tmp_path / "logs" / "app.log"
    p = ExpensePipeline(rules_path=RULES_PATH, log_path=log_path)
    # Redirect CSV paths to tmp_path
    p._csv_exporter.SUBMISSIONS_PATH = tmp_path / "submissions.csv"
    p._csv_exporter.DECISIONS_PATH = tmp_path / "decisions.csv"
    # Redirect upload dir
    with patch("src.pipeline.save_uploaded_file") as mock_save, \
         patch("src.pipeline.cleanup_upload"):
        mock_save.return_value = tmp_path / "invoice.png"
        yield p, mock_save, tmp_path


# ---------------------------------------------------------------------------
# run() tests
# ---------------------------------------------------------------------------

class TestPipelineRun:

    @patch("src.pipeline.route_file")
    def test_clean_match_returns_pending_approval(self, mock_route, tmp_path):
        mock_route.return_value = _clean_ocr()
        log_path = tmp_path / "logs" / "app.log"
        p = ExpensePipeline(rules_path=RULES_PATH, log_path=log_path)
        p._csv_exporter.SUBMISSIONS_PATH = tmp_path / "submissions.csv"
        p._csv_exporter.DECISIONS_PATH = tmp_path / "decisions.csv"

        uf = _make_uploaded_file()
        with patch("src.pipeline.save_uploaded_file", return_value=tmp_path / "invoice.png"), \
             patch("src.pipeline.cleanup_upload"):
            entry = p.run(
                uploaded_file=uf,
                employee_name="Alice",
                expense_type="travel",
                claimed_receipt_number="INV-001",
                claimed_vendor="Acme Corp",
                claimed_date="01/05/2026",
                claimed_excl_vat=1000.0,
                claimed_vat_7pct=70.0,
                claimed_incl_vat=1070.0,
            )

        assert entry.submission.status == SubmissionStatus.PENDING_APPROVAL
        assert "all_fields_match" in entry.submission.rules_triggered

    @patch("src.pipeline.route_file")
    def test_clean_match_saved_to_csv(self, mock_route, tmp_path):
        mock_route.return_value = _clean_ocr()
        log_path = tmp_path / "logs" / "app.log"
        p = ExpensePipeline(rules_path=RULES_PATH, log_path=log_path)
        p._csv_exporter.SUBMISSIONS_PATH = tmp_path / "submissions.csv"
        p._csv_exporter.DECISIONS_PATH = tmp_path / "decisions.csv"

        uf = _make_uploaded_file()
        with patch("src.pipeline.save_uploaded_file", return_value=tmp_path / "invoice.png"), \
             patch("src.pipeline.cleanup_upload"):
            p.run(
                uploaded_file=uf, employee_name="Alice", expense_type="travel",
                claimed_receipt_number="INV-001", claimed_vendor="Acme Corp",
                claimed_date="01/05/2026", claimed_excl_vat=1000.0,
                claimed_vat_7pct=70.0, claimed_incl_vat=1070.0,
            )

        subs = p._csv_exporter.load_submissions()
        assert len(subs) == 1
        assert subs[0].status == SubmissionStatus.PENDING_APPROVAL

    @patch("src.pipeline.route_file")
    def test_field_mismatch_returns_pending_review(self, mock_route, tmp_path):
        ocr = _clean_ocr()
        ocr.receipt_number = "DIFFERENT"
        mock_route.return_value = ocr
        log_path = tmp_path / "logs" / "app.log"
        p = ExpensePipeline(rules_path=RULES_PATH, log_path=log_path)
        p._csv_exporter.SUBMISSIONS_PATH = tmp_path / "submissions.csv"
        p._csv_exporter.DECISIONS_PATH = tmp_path / "decisions.csv"

        uf = _make_uploaded_file()
        with patch("src.pipeline.save_uploaded_file", return_value=tmp_path / "invoice.png"), \
             patch("src.pipeline.cleanup_upload"):
            entry = p.run(
                uploaded_file=uf, employee_name="Alice", expense_type="travel",
                claimed_receipt_number="INV-001", claimed_vendor="Acme Corp",
                claimed_date="01/05/2026", claimed_excl_vat=1000.0,
                claimed_vat_7pct=70.0, claimed_incl_vat=1070.0,
            )

        assert entry.submission.status == SubmissionStatus.PENDING_REVIEW
        assert "field_mismatch" in entry.submission.rules_triggered

    @patch("src.pipeline.route_file")
    def test_duplicate_invoice_returns_rejected(self, mock_route, tmp_path):
        mock_route.return_value = _clean_ocr()
        log_path = tmp_path / "logs" / "app.log"
        p = ExpensePipeline(rules_path=RULES_PATH, log_path=log_path)
        p._csv_exporter.SUBMISSIONS_PATH = tmp_path / "submissions.csv"
        p._csv_exporter.DECISIONS_PATH = tmp_path / "decisions.csv"

        uf = _make_uploaded_file()
        with patch("src.pipeline.save_uploaded_file", return_value=tmp_path / "invoice.png"), \
             patch("src.pipeline.cleanup_upload"):
            # First submission
            p.run(
                uploaded_file=uf, employee_name="Alice", expense_type="travel",
                claimed_receipt_number="INV-001", claimed_vendor="Acme Corp",
                claimed_date="01/05/2026", claimed_excl_vat=1000.0,
                claimed_vat_7pct=70.0, claimed_incl_vat=1070.0,
            )
            # Second with same receipt number (uf.read needs to reset)
            uf.read.return_value = b"fakebytes"
            entry = p.run(
                uploaded_file=uf, employee_name="Alice", expense_type="travel",
                claimed_receipt_number="INV-001", claimed_vendor="Acme Corp",
                claimed_date="01/05/2026", claimed_excl_vat=1000.0,
                claimed_vat_7pct=70.0, claimed_incl_vat=1070.0,
            )

        assert entry.submission.status == SubmissionStatus.REJECTED
        assert "duplicate_invoice" in entry.submission.rules_triggered

    @patch("src.pipeline.route_file")
    def test_unreadable_ocr_returns_rejected(self, mock_route, tmp_path):
        # Simulate extraction failure → all fields None
        mock_route.side_effect = Exception("Groq extraction failed")
        log_path = tmp_path / "logs" / "app.log"
        p = ExpensePipeline(rules_path=RULES_PATH, log_path=log_path)
        p._csv_exporter.SUBMISSIONS_PATH = tmp_path / "submissions.csv"
        p._csv_exporter.DECISIONS_PATH = tmp_path / "decisions.csv"

        uf = _make_uploaded_file()
        with patch("src.pipeline.save_uploaded_file", return_value=tmp_path / "invoice.png"), \
             patch("src.pipeline.cleanup_upload"):
            entry = p.run(
                uploaded_file=uf, employee_name="Alice", expense_type="travel",
                claimed_receipt_number="INV-001", claimed_vendor="Acme Corp",
                claimed_date="01/05/2026", claimed_excl_vat=1000.0,
                claimed_vat_7pct=70.0, claimed_incl_vat=1070.0,
            )

        assert entry.submission.status == SubmissionStatus.REJECTED
        assert "unreadable_invoice" in entry.submission.rules_triggered

    def test_unsupported_extension_raises_ocr_router_error(self, tmp_path):
        log_path = tmp_path / "logs" / "app.log"
        p = ExpensePipeline(rules_path=RULES_PATH, log_path=log_path)
        p._csv_exporter.SUBMISSIONS_PATH = tmp_path / "submissions.csv"
        p._csv_exporter.DECISIONS_PATH = tmp_path / "decisions.csv"

        uf = _make_uploaded_file(name="invoice.bmp")

        with patch("src.pipeline.save_uploaded_file", return_value=tmp_path / "invoice.bmp"), \
             patch("src.pipeline.cleanup_upload"), \
             patch("src.pipeline.route_file", side_effect=OcrRouterError("unsupported")):
            with pytest.raises(OcrRouterError):
                p.run(
                    uploaded_file=uf, employee_name="Alice", expense_type="travel",
                    claimed_receipt_number="INV-001", claimed_vendor="Acme Corp",
                    claimed_date="01/05/2026", claimed_excl_vat=1000.0,
                    claimed_vat_7pct=70.0, claimed_incl_vat=1070.0,
                )

        # Nothing should be saved when unsupported extension
        subs = p._csv_exporter.load_submissions()
        assert len(subs) == 0

    @patch("src.pipeline.route_file")
    def test_old_receipt_triggers_old_receipt_rule(self, mock_route, tmp_path):
        mock_route.return_value = _clean_ocr()
        log_path = tmp_path / "logs" / "app.log"
        p = ExpensePipeline(rules_path=RULES_PATH, log_path=log_path)
        p._csv_exporter.SUBMISSIONS_PATH = tmp_path / "submissions.csv"
        p._csv_exporter.DECISIONS_PATH = tmp_path / "decisions.csv"

        uf = _make_uploaded_file()
        with patch("src.pipeline.save_uploaded_file", return_value=tmp_path / "invoice.png"), \
             patch("src.pipeline.cleanup_upload"):
            entry = p.run(
                uploaded_file=uf, employee_name="Alice", expense_type="travel",
                claimed_receipt_number="INV-001", claimed_vendor="Acme Corp",
                claimed_date="01/05/2020",  # very old
                claimed_excl_vat=1000.0, claimed_vat_7pct=70.0, claimed_incl_vat=1070.0,
            )

        assert "old_receipt" in entry.submission.rules_triggered

    @patch("src.pipeline.route_file")
    def test_high_amount_triggers_rule(self, mock_route, tmp_path):
        high_ocr = _clean_ocr()
        high_ocr.incl_vat = 60000.0
        mock_route.return_value = high_ocr
        log_path = tmp_path / "logs" / "app.log"
        p = ExpensePipeline(rules_path=RULES_PATH, log_path=log_path)
        p._csv_exporter.SUBMISSIONS_PATH = tmp_path / "submissions.csv"
        p._csv_exporter.DECISIONS_PATH = tmp_path / "decisions.csv"

        uf = _make_uploaded_file()
        with patch("src.pipeline.save_uploaded_file", return_value=tmp_path / "invoice.png"), \
             patch("src.pipeline.cleanup_upload"):
            entry = p.run(
                uploaded_file=uf, employee_name="Alice", expense_type="travel",
                claimed_receipt_number="INV-001", claimed_vendor="Acme Corp",
                claimed_date="01/05/2026", claimed_excl_vat=56075.0,
                claimed_vat_7pct=3925.0, claimed_incl_vat=60000.0,
            )

        assert "high_amount" in entry.submission.rules_triggered


# ---------------------------------------------------------------------------
# record_decision() tests
# ---------------------------------------------------------------------------

class TestRecordDecision:

    def _setup_with_submission(self, tmp_path, status=SubmissionStatus.PENDING_REVIEW):
        """Helper: create a pipeline and pre-save one submission."""
        log_path = tmp_path / "logs" / "app.log"
        p = ExpensePipeline(rules_path=RULES_PATH, log_path=log_path)
        p._csv_exporter.SUBMISSIONS_PATH = tmp_path / "submissions.csv"
        p._csv_exporter.DECISIONS_PATH = tmp_path / "decisions.csv"

        from src.models.submission import ExpenseSubmission
        sub = ExpenseSubmission(
            submission_id="sub-001",
            timestamp="2026-05-01T10:00:00",
            employee_name="Alice",
            expense_type="travel",
            invoice_filename="invoice.png",
            claimed_receipt_number="INV-001",
            claimed_vendor="Acme Corp",
            claimed_date="01/05/2026",
            claimed_excl_vat=1000.0,
            claimed_vat_7pct=70.0,
            claimed_incl_vat=1070.0,
            status=status,
        )
        p._csv_exporter.save_submission(sub)
        return p

    def test_approve_saves_decision_and_returns_entry(self, tmp_path):
        p = self._setup_with_submission(tmp_path)
        with patch("src.pipeline.cleanup_upload"):
            entry = p.record_decision("sub-001", DecisionAction.APPROVE, "All good.")
        assert entry.decision is not None
        assert entry.decision.action == DecisionAction.APPROVE
        assert entry.decision.comment == "All good."

        decs = p._csv_exporter.load_decisions()
        assert len(decs) == 1
        assert decs[0].action == DecisionAction.APPROVE

    def test_reject_saves_decision_and_returns_entry(self, tmp_path):
        p = self._setup_with_submission(tmp_path)
        with patch("src.pipeline.cleanup_upload"):
            entry = p.record_decision("sub-001", DecisionAction.REJECT, "Wrong vendor.")
        assert entry.decision.action == DecisionAction.REJECT

        decs = p._csv_exporter.load_decisions()
        assert len(decs) == 1
        assert decs[0].action == DecisionAction.REJECT

    def test_invalid_submission_id_raises_value_error(self, tmp_path):
        p = self._setup_with_submission(tmp_path)
        with patch("src.pipeline.cleanup_upload"):
            with pytest.raises(ValueError):
                p.record_decision("nonexistent-id", DecisionAction.APPROVE, "comment")

    def test_record_decision_triggers_cleanup(self, tmp_path):
        p = self._setup_with_submission(tmp_path)
        with patch("src.pipeline.cleanup_upload") as mock_cleanup, \
             patch("src.utils.file_handler.get_upload_path", return_value=tmp_path / "file.png"):
            p.record_decision("sub-001", DecisionAction.APPROVE, "OK")
            mock_cleanup.assert_called_once()
