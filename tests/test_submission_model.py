"""
tests/test_submission_model.py
==============================
Tests for src/models/submission.py and src/models/decision.py
"""

import pytest
from src.models.submission import ExpenseSubmission, SubmissionStatus
from src.models.decision import ApproverDecision, AuditEntry, DecisionAction


# ---------------------------------------------------------------------------
# SubmissionStatus enum
# ---------------------------------------------------------------------------

class TestSubmissionStatus:
    def test_pending_review_value(self):
        assert SubmissionStatus.PENDING_REVIEW.value == "pending_review"

    def test_pending_approval_value(self):
        assert SubmissionStatus.PENDING_APPROVAL.value == "pending_approval"

    def test_rejected_value(self):
        assert SubmissionStatus.REJECTED.value == "rejected"

    def test_enum_from_value(self):
        assert SubmissionStatus("pending_review") == SubmissionStatus.PENDING_REVIEW


# ---------------------------------------------------------------------------
# DecisionAction enum
# ---------------------------------------------------------------------------

class TestDecisionAction:
    def test_approve_value(self):
        assert DecisionAction.APPROVE.value == "approve"

    def test_reject_value(self):
        assert DecisionAction.REJECT.value == "reject"

    def test_enum_from_value(self):
        assert DecisionAction("approve") == DecisionAction.APPROVE


# ---------------------------------------------------------------------------
# ExpenseSubmission dataclass
# ---------------------------------------------------------------------------

def _make_submission(**overrides) -> ExpenseSubmission:
    defaults = dict(
        submission_id="sub-001",
        timestamp="2026-05-01T10:00:00",
        employee_name="Alice",
        expense_type="travel",
        invoice_filename="invoice.png",
        claimed_receipt_number="INV-001",
        claimed_vendor="Acme",
        claimed_date="01/05/2026",
        claimed_excl_vat=1000.0,
        claimed_vat_7pct=70.0,
        claimed_incl_vat=1070.0,
    )
    defaults.update(overrides)
    return ExpenseSubmission(**defaults)


class TestExpenseSubmission:
    def test_mandatory_fields_set(self):
        sub = _make_submission()
        assert sub.submission_id == "sub-001"
        assert sub.timestamp == "2026-05-01T10:00:00"
        assert sub.employee_name == "Alice"
        assert sub.expense_type == "travel"
        assert sub.invoice_filename == "invoice.png"
        assert sub.claimed_receipt_number == "INV-001"
        assert sub.claimed_vendor == "Acme"
        assert sub.claimed_date == "01/05/2026"
        assert sub.claimed_excl_vat == 1000.0
        assert sub.claimed_vat_7pct == 70.0
        assert sub.claimed_incl_vat == 1070.0

    def test_ocr_fields_default_none(self):
        sub = _make_submission()
        assert sub.ocr_receipt_number is None
        assert sub.ocr_vendor is None
        assert sub.ocr_date is None
        assert sub.ocr_excl_vat is None
        assert sub.ocr_vat_7pct is None
        assert sub.ocr_incl_vat is None

    def test_match_fields_default_none(self):
        sub = _make_submission()
        assert sub.match_receipt_number is None
        assert sub.match_vendor is None
        assert sub.match_date is None
        assert sub.match_excl_vat is None
        assert sub.match_vat_7pct is None
        assert sub.match_incl_vat is None

    def test_rules_triggered_defaults_empty_string(self):
        sub = _make_submission()
        assert sub.rules_triggered == ""

    def test_status_defaults_to_pending_review(self):
        sub = _make_submission()
        assert sub.status == SubmissionStatus.PENDING_REVIEW

    def test_employee_name_optional_empty_string(self):
        # DD-001: employee_name is optional free text
        sub = _make_submission(employee_name="")
        assert sub.employee_name == ""

    def test_ocr_fields_populated(self):
        sub = _make_submission(
            ocr_receipt_number="INV-001",
            ocr_vendor="Acme Co.",
            ocr_date="01/05/2026",
            ocr_excl_vat=1000.0,
            ocr_vat_7pct=70.0,
            ocr_incl_vat=1070.0,
        )
        assert sub.ocr_receipt_number == "INV-001"
        assert sub.ocr_vendor == "Acme Co."
        assert sub.ocr_incl_vat == 1070.0


# ---------------------------------------------------------------------------
# ApproverDecision dataclass
# ---------------------------------------------------------------------------

class TestApproverDecision:
    def test_all_fields_set(self):
        d = ApproverDecision(
            decision_id="dec-001",
            submission_id="sub-001",
            timestamp="2026-05-01T11:00:00",
            action=DecisionAction.APPROVE,
            comment="Looks good.",
        )
        assert d.decision_id == "dec-001"
        assert d.submission_id == "sub-001"
        assert d.timestamp == "2026-05-01T11:00:00"
        assert d.action == DecisionAction.APPROVE
        assert d.comment == "Looks good."

    def test_reject_action(self):
        d = ApproverDecision(
            decision_id="dec-002",
            submission_id="sub-002",
            timestamp="2026-05-01T12:00:00",
            action=DecisionAction.REJECT,
            comment="Duplicate invoice.",
        )
        assert d.action == DecisionAction.REJECT


# ---------------------------------------------------------------------------
# AuditEntry dataclass
# ---------------------------------------------------------------------------

class TestAuditEntry:
    def test_decision_defaults_to_none(self):
        sub = _make_submission()
        entry = AuditEntry(submission=sub)
        assert entry.decision is None

    def test_decision_populated(self):
        sub = _make_submission()
        dec = ApproverDecision(
            decision_id="dec-001",
            submission_id="sub-001",
            timestamp="2026-05-01T11:00:00",
            action=DecisionAction.APPROVE,
            comment="OK",
        )
        entry = AuditEntry(submission=sub, decision=dec)
        assert entry.decision == dec
        assert entry.submission == sub
