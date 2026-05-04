"""
tests/test_csv_exporter.py
==========================
Tests for src/exporters/csv_exporter.py
"""

import csv
import pytest
from pathlib import Path
from unittest.mock import patch

from src.exporters.csv_exporter import CsvExporter
from src.models.decision import ApproverDecision, AuditEntry, DecisionAction
from src.models.submission import ExpenseSubmission, SubmissionStatus


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_submission(**overrides) -> ExpenseSubmission:
    defaults = dict(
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
        status=SubmissionStatus.PENDING_APPROVAL,
    )
    defaults.update(overrides)
    return ExpenseSubmission(**defaults)


def _make_decision(**overrides) -> ApproverDecision:
    defaults = dict(
        decision_id="dec-001",
        submission_id="sub-001",
        timestamp="2026-05-01T11:00:00",
        action=DecisionAction.APPROVE,
        comment="Looks good.",
    )
    defaults.update(overrides)
    return ApproverDecision(**defaults)


@pytest.fixture
def exporter(tmp_path):
    """CsvExporter with paths redirected to tmp_path."""
    e = CsvExporter()
    e.SUBMISSIONS_PATH = tmp_path / "submissions.csv"
    e.DECISIONS_PATH = tmp_path / "decisions.csv"
    return e


# ---------------------------------------------------------------------------
# save_submission
# ---------------------------------------------------------------------------

class TestSaveSubmission:
    def test_creates_file_with_header_if_missing(self, exporter):
        sub = _make_submission()
        exporter.save_submission(sub)
        assert exporter.SUBMISSIONS_PATH.exists()
        with exporter.SUBMISSIONS_PATH.open() as fh:
            reader = csv.DictReader(fh)
            assert "submission_id" in reader.fieldnames

    def test_appends_row(self, exporter):
        sub1 = _make_submission(submission_id="sub-001", claimed_receipt_number="INV-001")
        sub2 = _make_submission(submission_id="sub-002", claimed_receipt_number="INV-002")
        exporter.save_submission(sub1)
        exporter.save_submission(sub2)
        subs = exporter.load_submissions()
        assert len(subs) == 2

    def test_none_values_written_as_empty_string(self, exporter):
        sub = _make_submission(ocr_vendor=None, ocr_excl_vat=None)
        exporter.save_submission(sub)
        with exporter.SUBMISSIONS_PATH.open() as fh:
            reader = csv.DictReader(fh)
            row = next(reader)
        assert row["ocr_vendor"] == ""
        assert row["ocr_excl_vat"] == ""

    def test_bool_true_written_as_true_string(self, exporter):
        sub = _make_submission(match_receipt_number=True)
        exporter.save_submission(sub)
        with exporter.SUBMISSIONS_PATH.open() as fh:
            reader = csv.DictReader(fh)
            row = next(reader)
        assert row["match_receipt_number"] == "True"

    def test_status_written_as_value(self, exporter):
        sub = _make_submission(status=SubmissionStatus.REJECTED)
        exporter.save_submission(sub)
        with exporter.SUBMISSIONS_PATH.open() as fh:
            reader = csv.DictReader(fh)
            row = next(reader)
        assert row["status"] == "rejected"


# ---------------------------------------------------------------------------
# save_decision
# ---------------------------------------------------------------------------

class TestSaveDecision:
    def test_creates_file_with_header_if_missing(self, exporter):
        dec = _make_decision()
        exporter.save_decision(dec)
        assert exporter.DECISIONS_PATH.exists()
        with exporter.DECISIONS_PATH.open() as fh:
            reader = csv.DictReader(fh)
            assert "decision_id" in reader.fieldnames

    def test_appends_row(self, exporter):
        dec1 = _make_decision(decision_id="dec-001", submission_id="sub-001")
        dec2 = _make_decision(decision_id="dec-002", submission_id="sub-002")
        exporter.save_decision(dec1)
        exporter.save_decision(dec2)
        decs = exporter.load_decisions()
        assert len(decs) == 2

    def test_action_written_as_value(self, exporter):
        dec = _make_decision(action=DecisionAction.REJECT)
        exporter.save_decision(dec)
        with exporter.DECISIONS_PATH.open() as fh:
            reader = csv.DictReader(fh)
            row = next(reader)
        assert row["action"] == "reject"


# ---------------------------------------------------------------------------
# load_submissions
# ---------------------------------------------------------------------------

class TestLoadSubmissions:
    def test_empty_list_if_file_missing(self, exporter):
        result = exporter.load_submissions()
        assert result == []

    def test_correct_deserialization(self, exporter):
        sub = _make_submission(
            ocr_receipt_number="INV-001",
            ocr_vendor="Acme Corp",
            ocr_excl_vat=1000.0,
            match_receipt_number=True,
            match_vendor=False,
            match_excl_vat=None,
            status=SubmissionStatus.PENDING_REVIEW,
        )
        exporter.save_submission(sub)
        loaded = exporter.load_submissions()
        assert len(loaded) == 1
        s = loaded[0]
        assert s.submission_id == "sub-001"
        assert s.ocr_receipt_number == "INV-001"
        assert s.ocr_excl_vat == 1000.0
        assert s.match_receipt_number is True
        assert s.match_vendor is False
        assert s.match_excl_vat is None
        assert s.status == SubmissionStatus.PENDING_REVIEW
        assert s.claimed_excl_vat == 1000.0

    def test_none_ocr_restored_on_load(self, exporter):
        sub = _make_submission(ocr_vendor=None)
        exporter.save_submission(sub)
        loaded = exporter.load_submissions()
        assert loaded[0].ocr_vendor is None


# ---------------------------------------------------------------------------
# load_decisions
# ---------------------------------------------------------------------------

class TestLoadDecisions:
    def test_empty_list_if_file_missing(self, exporter):
        result = exporter.load_decisions()
        assert result == []

    def test_correct_deserialization(self, exporter):
        dec = _make_decision(action=DecisionAction.REJECT, comment="Bad invoice")
        exporter.save_decision(dec)
        loaded = exporter.load_decisions()
        assert len(loaded) == 1
        d = loaded[0]
        assert d.decision_id == "dec-001"
        assert d.action == DecisionAction.REJECT
        assert d.comment == "Bad invoice"


# ---------------------------------------------------------------------------
# get_pending_submissions
# ---------------------------------------------------------------------------

class TestGetPendingSubmissions:
    def test_excludes_decided_submissions(self, exporter):
        sub = _make_submission(status=SubmissionStatus.PENDING_REVIEW)
        dec = _make_decision()
        exporter.save_submission(sub)
        exporter.save_decision(dec)
        pending = exporter.get_pending_submissions()
        assert len(pending) == 0

    def test_excludes_rejected_submissions(self, exporter):
        sub = _make_submission(status=SubmissionStatus.REJECTED)
        exporter.save_submission(sub)
        pending = exporter.get_pending_submissions()
        assert len(pending) == 0

    def test_includes_undecided_pending_review(self, exporter):
        sub = _make_submission(status=SubmissionStatus.PENDING_REVIEW)
        exporter.save_submission(sub)
        pending = exporter.get_pending_submissions()
        assert len(pending) == 1
        assert pending[0].decision is None

    def test_includes_undecided_pending_approval(self, exporter):
        sub = _make_submission(status=SubmissionStatus.PENDING_APPROVAL)
        exporter.save_submission(sub)
        pending = exporter.get_pending_submissions()
        assert len(pending) == 1

    def test_empty_when_no_file(self, exporter):
        pending = exporter.get_pending_submissions()
        assert pending == []


# ---------------------------------------------------------------------------
# get_submission_ids
# ---------------------------------------------------------------------------

class TestGetSubmissionReceiptNumbers:
    def test_empty_list_if_file_missing(self, exporter):
        result = exporter.get_submission_ids()
        assert result == []

    def test_includes_all_submissions_including_rejected(self, exporter):
        sub1 = _make_submission(submission_id="sub-001", claimed_receipt_number="INV-001",
                                status=SubmissionStatus.REJECTED)
        sub2 = _make_submission(submission_id="sub-002", claimed_receipt_number="INV-002",
                                status=SubmissionStatus.PENDING_APPROVAL)
        exporter.save_submission(sub1)
        exporter.save_submission(sub2)
        nums = exporter.get_submission_ids()
        assert "INV-001" in nums
        assert "INV-002" in nums
        assert len(nums) == 2
