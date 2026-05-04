"""
tests/test_reconciler.py
========================
Tests for src/parsers/reconciler.py
"""

import pytest
from src.models.invoice import InvoiceRecord
from src.models.submission import ExpenseSubmission, SubmissionStatus
from src.parsers.reconciler import Reconciler, FieldMatchResult, ReconciliationResult


RULES = {
    "fuzzy_match_threshold": 80,
    "amount_tolerance_thb": 0.01,
}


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
    )
    defaults.update(overrides)
    return ExpenseSubmission(**defaults)


def _make_ocr(**overrides) -> InvoiceRecord:
    defaults = dict(
        filename="invoice.png",
        receipt_number="INV-001",
        vendor="Acme Corp",
        date="01/05/2026",
        excl_vat=1000.0,
        vat_7pct=70.0,
        incl_vat=1070.0,
    )
    defaults.update(overrides)
    return InvoiceRecord(**defaults)


class TestReconcilerAllMatch:
    def test_all_fields_match_sets_all_matched_true(self):
        sub = _make_submission()
        ocr = _make_ocr()
        result = Reconciler().reconcile(sub, ocr, RULES)
        assert result.all_matched is True

    def test_all_fields_match_each_field_true(self):
        sub = _make_submission()
        ocr = _make_ocr()
        result = Reconciler().reconcile(sub, ocr, RULES)
        assert result.receipt_number.matched is True
        assert result.vendor.matched is True
        assert result.date.matched is True
        assert result.excl_vat.matched is True
        assert result.vat_7pct.matched is True
        assert result.incl_vat.matched is True


class TestReconcilerMismatch:
    def test_receipt_number_mismatch_sets_all_matched_false(self):
        sub = _make_submission(claimed_receipt_number="INV-999")
        ocr = _make_ocr()
        result = Reconciler().reconcile(sub, ocr, RULES)
        assert result.all_matched is False
        assert result.receipt_number.matched is False

    def test_vendor_mismatch_below_threshold(self):
        sub = _make_submission(claimed_vendor="Completely Different Name XYZ")
        ocr = _make_ocr()
        result = Reconciler().reconcile(sub, ocr, RULES)
        assert result.vendor.matched is False
        assert result.all_matched is False

    def test_amount_outside_tolerance(self):
        sub = _make_submission(claimed_incl_vat=1071.0)  # 1 THB diff > 0.01
        ocr = _make_ocr()
        result = Reconciler().reconcile(sub, ocr, RULES)
        assert result.incl_vat.matched is False
        assert result.all_matched is False


class TestReconcilerOcrNone:
    def test_ocr_field_none_returns_matched_none(self):
        sub = _make_submission()
        ocr = _make_ocr(receipt_number=None)
        result = Reconciler().reconcile(sub, ocr, RULES)
        assert result.receipt_number.matched is None

    def test_ocr_field_none_sets_all_matched_false(self):
        sub = _make_submission()
        ocr = _make_ocr(vendor=None)
        result = Reconciler().reconcile(sub, ocr, RULES)
        assert result.all_matched is False

    def test_all_ocr_none_all_matched_false(self):
        sub = _make_submission()
        ocr = InvoiceRecord(filename="invoice.png")  # all fields None
        result = Reconciler().reconcile(sub, ocr, RULES)
        assert result.all_matched is False
        assert result.receipt_number.matched is None
        assert result.vendor.matched is None
        assert result.date.matched is None
        assert result.excl_vat.matched is None
        assert result.vat_7pct.matched is None
        assert result.incl_vat.matched is None


class TestMatchExact:
    def test_exact_match_case_insensitive(self):
        r = Reconciler()
        result = r._match_exact("INV-001", "inv-001")
        assert result.matched is True
        assert result.match_type == "exact"

    def test_exact_match_strips_whitespace(self):
        r = Reconciler()
        result = r._match_exact("  INV-001 ", "INV-001")
        assert result.matched is True

    def test_exact_mismatch(self):
        r = Reconciler()
        result = r._match_exact("INV-001", "INV-002")
        assert result.matched is False

    def test_exact_ocr_none_returns_none(self):
        r = Reconciler()
        result = r._match_exact("INV-001", None)
        assert result.matched is None
        assert result.match_type == "exact"


class TestMatchFuzzy:
    def test_fuzzy_above_threshold(self):
        r = Reconciler()
        result = r._match_fuzzy("Acme Corp", "Acme Corp.", 80)
        assert result.matched is True
        assert result.match_type == "fuzzy"

    def test_fuzzy_exact_string(self):
        r = Reconciler()
        result = r._match_fuzzy("Acme Corp", "Acme Corp", 80)
        assert result.matched is True

    def test_fuzzy_below_threshold(self):
        r = Reconciler()
        result = r._match_fuzzy("Acme Corp", "ZZZ Different Company ABC", 80)
        assert result.matched is False

    def test_fuzzy_ocr_none_returns_none(self):
        r = Reconciler()
        result = r._match_fuzzy("Acme Corp", None, 80)
        assert result.matched is None


class TestMatchAmount:
    def test_amount_within_tolerance(self):
        r = Reconciler()
        result = r._match_amount(1000.0, 1000.005, 0.01)
        assert result.matched is True
        assert result.match_type == "tolerance"

    def test_amount_exactly_at_tolerance(self):
        r = Reconciler()
        result = r._match_amount(1000.0, 1000.01, 0.01)
        assert result.matched is True

    def test_amount_outside_tolerance(self):
        r = Reconciler()
        result = r._match_amount(1000.0, 1000.02, 0.01)
        assert result.matched is False

    def test_amount_ocr_none_returns_none(self):
        r = Reconciler()
        result = r._match_amount(1000.0, None, 0.01)
        assert result.matched is None


class TestMatchDate:
    def test_date_exact_match_ce(self):
        r = Reconciler()
        result = r._match_date("01/05/2026", "01/05/2026")
        assert result.matched is True
        assert result.match_type == "date"

    def test_date_be_year_normalized(self):
        # 01/05/2569 (BE) should normalize to 01/05/2026
        r = Reconciler()
        result = r._match_date("01/05/2026", "01/05/2569")
        assert result.matched is True

    def test_date_mismatch(self):
        r = Reconciler()
        result = r._match_date("01/05/2026", "02/05/2026")
        assert result.matched is False

    def test_date_ocr_none_returns_none(self):
        r = Reconciler()
        result = r._match_date("01/05/2026", None)
        assert result.matched is None

    def test_date_claimed_unparseable_returns_false(self):
        r = Reconciler()
        result = r._match_date("not-a-date", "01/05/2026")
        assert result.matched is False


class TestReconciliationResultTypes:
    def test_match_types_correct(self):
        sub = _make_submission()
        ocr = _make_ocr()
        result = Reconciler().reconcile(sub, ocr, RULES)
        assert result.receipt_number.match_type == "exact"
        assert result.vendor.match_type == "fuzzy"
        assert result.date.match_type == "date"
        assert result.excl_vat.match_type == "tolerance"
        assert result.vat_7pct.match_type == "tolerance"
        assert result.incl_vat.match_type == "tolerance"
