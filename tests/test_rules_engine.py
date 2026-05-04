"""
tests/test_rules_engine.py
==========================
Tests for src/rules/rules_engine.py
"""

import json
import pytest
from pathlib import Path

from src.models.invoice import InvoiceRecord
from src.models.submission import ExpenseSubmission, SubmissionStatus
from src.parsers.reconciler import Reconciler, ReconciliationResult
from src.rules.rules_engine import RulesEngine, RulesLoadError, load_rules


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

RULES_PATH = Path("src/rules/rules.json")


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


def _reconcile(sub: ExpenseSubmission, ocr: InvoiceRecord, rules: dict) -> ReconciliationResult:
    return Reconciler().reconcile(sub, ocr, rules)


# ---------------------------------------------------------------------------
# load_rules
# ---------------------------------------------------------------------------

class TestLoadRules:
    def test_valid_file_returns_dict(self):
        result = load_rules(RULES_PATH)
        assert isinstance(result, dict)
        assert "global" in result
        assert "type_rules" in result

    def test_missing_file_raises_rules_load_error(self, tmp_path):
        with pytest.raises(RulesLoadError):
            load_rules(tmp_path / "nonexistent.json")

    def test_invalid_json_raises_rules_load_error(self, tmp_path):
        bad = tmp_path / "bad.json"
        bad.write_text("{ this is not json }", encoding="utf-8")
        with pytest.raises(RulesLoadError):
            load_rules(bad)


# ---------------------------------------------------------------------------
# RulesEngine.get_rules
# ---------------------------------------------------------------------------

class TestGetRules:
    def setup_method(self):
        self.engine = RulesEngine(RULES_PATH)

    def test_unknown_type_returns_global_rules_only(self):
        rules = self.engine.get_rules("nonexistent_type")
        assert "fuzzy_match_threshold" in rules
        assert rules["fuzzy_match_threshold"] == 80

    def test_travel_returns_global_rules(self):
        rules = self.engine.get_rules("travel")
        assert rules["fuzzy_match_threshold"] == 80
        assert rules["amount_tolerance_thb"] == 0.01

    def test_meal_overrides_amount_limit(self):
        # rules.json: meal.amount_limit_thb = 500 overrides global 50000
        rules = self.engine.get_rules("meal")
        assert rules["amount_limit_thb"] == 500

    def test_comment_keys_not_in_merged(self):
        rules = self.engine.get_rules("meal")
        assert "_comment" not in rules

    def test_global_keys_preserved_when_not_overridden(self):
        rules = self.engine.get_rules("meal")
        assert rules["fuzzy_match_threshold"] == 80


# ---------------------------------------------------------------------------
# RulesEngine.evaluate
# ---------------------------------------------------------------------------

class TestEvaluate:
    def setup_method(self):
        self.engine = RulesEngine(RULES_PATH)
        self.rules = self.engine.get_rules("travel")

    def test_all_fields_match_triggers_all_fields_match(self):
        sub = _make_submission()
        ocr = _make_ocr()
        recon = _reconcile(sub, ocr, self.rules)
        triggered = self.engine.evaluate(sub, recon, [])
        assert "all_fields_match" in triggered
        assert "field_mismatch" not in triggered

    def test_field_mismatch_triggers_field_mismatch(self):
        sub = _make_submission(claimed_receipt_number="WRONG")
        ocr = _make_ocr()
        recon = _reconcile(sub, ocr, self.rules)
        triggered = self.engine.evaluate(sub, recon, [])
        assert "field_mismatch" in triggered
        assert "all_fields_match" not in triggered

    def test_duplicate_invoice_triggered(self):
        sub = _make_submission()
        ocr = _make_ocr()
        recon = _reconcile(sub, ocr, self.rules)
        triggered = self.engine.evaluate(sub, recon, ["INV-001"])
        assert "duplicate_invoice" in triggered

    def test_no_duplicate_when_different_receipt(self):
        sub = _make_submission()
        ocr = _make_ocr()
        recon = _reconcile(sub, ocr, self.rules)
        triggered = self.engine.evaluate(sub, recon, ["OTHER-001"])
        assert "duplicate_invoice" not in triggered

    def test_old_receipt_triggered_for_old_date(self):
        sub = _make_submission(claimed_date="01/05/2020")  # > 365 days ago
        ocr = _make_ocr()
        recon = _reconcile(sub, ocr, self.rules)
        triggered = self.engine.evaluate(sub, recon, [])
        assert "old_receipt" in triggered

    def test_old_receipt_not_triggered_for_recent_date(self):
        sub = _make_submission(claimed_date="01/05/2026")  # recent
        ocr = _make_ocr()
        recon = _reconcile(sub, ocr, self.rules)
        triggered = self.engine.evaluate(sub, recon, [])
        assert "old_receipt" not in triggered

    def test_high_amount_triggered(self):
        sub = _make_submission(claimed_incl_vat=60000.0)
        ocr = _make_ocr(incl_vat=60000.0)
        recon = _reconcile(sub, ocr, self.rules)
        triggered = self.engine.evaluate(sub, recon, [])
        assert "high_amount" in triggered

    def test_high_amount_not_triggered_at_limit(self):
        sub = _make_submission(claimed_incl_vat=50000.0)
        ocr = _make_ocr(incl_vat=50000.0)
        recon = _reconcile(sub, ocr, self.rules)
        triggered = self.engine.evaluate(sub, recon, [])
        assert "high_amount" not in triggered

    def test_unreadable_invoice_when_all_ocr_none(self):
        sub = _make_submission(
            ocr_receipt_number=None,
            ocr_vendor=None,
            ocr_date=None,
            ocr_excl_vat=None,
            ocr_vat_7pct=None,
            ocr_incl_vat=None,
        )
        ocr = InvoiceRecord(filename="invoice.png")
        recon = _reconcile(sub, ocr, self.rules)
        triggered = self.engine.evaluate(sub, recon, [])
        assert "unreadable_invoice" in triggered

    def test_high_uncertainty_never_triggered(self):
        """high_uncertainty is dormant — must never appear in triggered rules."""
        sub = _make_submission()
        ocr = _make_ocr()
        recon = _reconcile(sub, ocr, self.rules)
        triggered = self.engine.evaluate(sub, recon, [])
        assert "high_uncertainty" not in triggered

    def test_multiple_rules_can_trigger_together(self):
        sub = _make_submission(claimed_incl_vat=60000.0, claimed_date="01/05/2020")
        ocr = _make_ocr(incl_vat=60000.0)
        recon = _reconcile(sub, ocr, self.rules)
        triggered = self.engine.evaluate(sub, recon, [])
        assert "high_amount" in triggered
        assert "old_receipt" in triggered


# ---------------------------------------------------------------------------
# RulesEngine.determine_status
# ---------------------------------------------------------------------------

class TestDetermineStatus:
    def setup_method(self):
        self.engine = RulesEngine(RULES_PATH)

    def test_duplicate_invoice_returns_rejected(self):
        assert self.engine.determine_status(["duplicate_invoice"]) == SubmissionStatus.REJECTED

    def test_unreadable_invoice_returns_rejected(self):
        assert self.engine.determine_status(["unreadable_invoice"]) == SubmissionStatus.REJECTED

    def test_all_fields_match_returns_pending_approval(self):
        assert self.engine.determine_status(["all_fields_match"]) == SubmissionStatus.PENDING_APPROVAL

    def test_field_mismatch_returns_pending_review(self):
        assert self.engine.determine_status(["field_mismatch"]) == SubmissionStatus.PENDING_REVIEW

    def test_old_receipt_returns_pending_review(self):
        assert self.engine.determine_status(["old_receipt", "field_mismatch"]) == SubmissionStatus.PENDING_REVIEW

    def test_high_amount_returns_pending_review(self):
        assert self.engine.determine_status(["all_fields_match", "high_amount"]) == SubmissionStatus.PENDING_APPROVAL

    def test_rejection_wins_over_all_fields_match(self):
        # If both duplicate and all_fields_match somehow triggered, REJECTED wins
        assert self.engine.determine_status(["duplicate_invoice", "all_fields_match"]) == SubmissionStatus.REJECTED

    def test_empty_triggers_returns_pending_review(self):
        assert self.engine.determine_status([]) == SubmissionStatus.PENDING_REVIEW
