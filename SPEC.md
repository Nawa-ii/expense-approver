# SPEC.md — Expense Approver System
**Version:** 1.0.0
**Author:** Arch (Software Architect)
**Date:** 2026-05-01
**Status:** APPROVED — Developer may proceed

---

## 1. System Overview

The Expense Approver is a Streamlit web application that allows employees to submit expense
reimbursement claims by uploading an invoice and entering their claimed values. The system:

1. Extracts invoice data via Groq Vision OCR
2. Reconciles the employee's claimed values against OCR-extracted values
3. Applies configurable business rules
4. Routes the submission to either auto-queue (clean match) or flagged review
5. Provides an approver queue where managers Approve or Reject with mandatory comments
6. Writes a full audit trail to CSV and log files

The system is sandboxed — no database, no authentication, no email. CSV files serve as
persistent storage during this phase. All business rules are externalized to `rules.json`.

---

## 2. Technology Stack

| Layer | Library | Version Constraint | Notes |
|---|---|---|---|
| UI | streamlit | >=1.32.0 | Two-page app (Employee + Approver) |
| OCR | groq | >=0.9.0 | Groq Vision API — inherited |
| PDF conversion | pymupdf (fitz) | >=1.24.0 | Page 1 → PNG at 200 DPI — inherited |
| Fuzzy matching | thefuzz | >=0.22.1 | Vendor name similarity |
| Fuzzy matching (speed) | python-levenshtein | >=0.25.0 | Optional speedup for thefuzz |
| Env vars | python-dotenv | >=1.0.0 | .env loader — inherited |
| Data validation | dataclasses | stdlib | Models layer |
| Typing | typing | stdlib | All annotations |
| Logging | logging | stdlib | Inherited logger contract |
| Date handling | datetime | stdlib | Date arithmetic |
| CSV I/O | csv | stdlib | Storage layer |
| JSON config | json | stdlib | rules.json loader |
| UUID | uuid | stdlib | Submission ID generation |
| Path handling | pathlib | stdlib | All file operations |

No database, no ORM, no authentication library in this phase.

---

## 3. Folder Structure

```
expense-approver/
├── agents/                          # Agent profiles (already exist — do not touch)
│   ├── arch_profile.md
│   ├── dev_profile.md
│   └── revy_profile.md
├── src/
│   ├── models/
│   │   ├── __init__.py
│   │   ├── invoice.py               # COPIED from invoice-reader-API (do not modify)
│   │   ├── submission.py            # NEW — ExpenseSubmission, SubmissionStatus
│   │   └── decision.py              # NEW — ApproverDecision, DecisionAction, AuditEntry
│   ├── ocr/
│   │   ├── __init__.py
│   │   ├── groq_client.py           # COPIED from invoice-reader-API (do not modify)
│   │   └── ocr_router.py            # NEW — routes file to GroqClient, returns InvoiceRecord
│   ├── parsers/
│   │   ├── __init__.py
│   │   ├── date_normalizer.py       # COPIED from invoice-reader-API (do not modify)
│   │   ├── vat_validator.py         # COPIED from invoice-reader-API (do not modify)
│   │   └── reconciler.py            # NEW — field-by-field claim vs OCR comparison
│   ├── rules/
│   │   ├── __init__.py
│   │   ├── rules_engine.py          # NEW — loads rules.json, applies global + type rules
│   │   └── rules.json               # NEW — all configurable thresholds and limits
│   ├── exporters/
│   │   ├── __init__.py
│   │   ├── csv_exporter.py          # NEW — reads/writes submissions.csv + decisions.csv
│   │   └── audit_logger.py          # NEW — writes human-readable audit log entries
│   ├── utils/
│   │   ├── __init__.py
│   │   ├── logger.py                # COPIED from invoice-reader-API (do not modify)
│   │   ├── api_logger.py            # COPIED from invoice-reader-API (do not modify)
│   │   └── file_handler.py          # NEW — saves uploaded file to temp/uploads/
│   └── pipeline.py                  # NEW — orchestrates full submission flow end-to-end
├── tests/
│   ├── __init__.py
│   ├── test_reconciler.py           # Revy fills these
│   ├── test_rules_engine.py
│   ├── test_csv_exporter.py
│   ├── test_submission_model.py
│   └── test_pipeline.py
├── data/
│   ├── submissions.csv              # Created at runtime if missing
│   └── decisions.csv               # Created at runtime if missing
├── logs/
│   ├── app.log                      # Created at runtime
│   └── api_calls.log                # Created at runtime
├── temp/
│   └── uploads/                     # Uploaded invoice images (runtime)
├── .env.example
├── .gitignore
├── requirements.txt
├── app.py                           # Streamlit entry point
├── SPEC.md
├── REQUIREMENTS.md
└── CLAUDE.md
```

---

## 4. Data Schemas

### 4.1 ExpenseSubmission

Represents one employee submission attempt. Written to `submissions.csv`.

```python
@dataclass
class ExpenseSubmission:
    submission_id: str                   # UUID4 string — generated on creation
    timestamp: str                       # ISO 8601: YYYY-MM-DDTHH:MM:SS
    employee_name: str                   # Free text, mandatory
    expense_type: str                    # e.g. "travel", "meal", "accommodation", "other"
    invoice_filename: str                # Original uploaded filename

    # Employee-claimed values (all mandatory — blank blocked by UI)
    claimed_receipt_number: str
    claimed_vendor: str
    claimed_date: str                    # As entered (normalized before comparison)
    claimed_excl_vat: float
    claimed_vat_7pct: float
    claimed_incl_vat: float

    # OCR-extracted values (may be None if extraction failed)
    ocr_receipt_number: Optional[str]
    ocr_vendor: Optional[str]
    ocr_date: Optional[str]
    ocr_excl_vat: Optional[float]
    ocr_vat_7pct: Optional[float]
    ocr_incl_vat: Optional[float]

    # Reconciliation results (field-level match results — True/False/None)
    match_receipt_number: Optional[bool]
    match_vendor: Optional[bool]
    match_date: Optional[bool]
    match_excl_vat: Optional[bool]
    match_vat_7pct: Optional[bool]
    match_incl_vat: Optional[bool]

    # Business rules triggered (comma-separated rule names)
    rules_triggered: str                 # e.g. "old_receipt,high_amount" or ""

    # Routing outcome
    status: SubmissionStatus             # pending_review / pending_approval / rejected
```

### 4.2 SubmissionStatus

```python
class SubmissionStatus(enum.Enum):
    PENDING_REVIEW   = "pending_review"   # Flagged — approver must review mismatch
    PENDING_APPROVAL = "pending_approval" # Clean match — approver does one-click confirm
    REJECTED         = "rejected"          # Rejected immediately (e.g. duplicate invoice)
```

### 4.3 ApproverDecision

Represents one approver action. Written to `decisions.csv`.

```python
@dataclass
class ApproverDecision:
    decision_id: str           # UUID4 string
    submission_id: str         # FK → ExpenseSubmission.submission_id
    timestamp: str             # ISO 8601
    action: DecisionAction     # approve / reject
    comment: str               # Mandatory — blank blocked by UI
```

### 4.4 DecisionAction

```python
class DecisionAction(enum.Enum):
    APPROVE = "approve"
    REJECT  = "reject"
```

### 4.5 AuditEntry

In-memory aggregation of submission + decision for display and logging. Not written to CSV directly.

```python
@dataclass
class AuditEntry:
    submission: ExpenseSubmission
    decision: Optional[ApproverDecision]  # None until actioned
```

---

## 5. submissions.csv Schema

All columns are present from day one. Empty string for missing optional values.

| Column | Type | Notes |
|---|---|---|
| submission_id | str | UUID4 |
| timestamp | str | ISO 8601 |
| employee_name | str | |
| expense_type | str | "travel" / "meal" / "accommodation" / "office_supplies" / "other" |
| invoice_filename | str | |
| claimed_receipt_number | str | |
| claimed_vendor | str | |
| claimed_date | str | |
| claimed_excl_vat | float | |
| claimed_vat_7pct | float | |
| claimed_incl_vat | float | |
| ocr_receipt_number | str or "" | "" if OCR returned None |
| ocr_vendor | str or "" | |
| ocr_date | str or "" | |
| ocr_excl_vat | float or "" | |
| ocr_vat_7pct | float or "" | |
| ocr_incl_vat | float or "" | |
| match_receipt_number | bool or "" | "" if OCR field was None |
| match_vendor | bool or "" | |
| match_date | bool or "" | |
| match_excl_vat | bool or "" | |
| match_vat_7pct | bool or "" | |
| match_incl_vat | bool or "" | |
| rules_triggered | str | Comma-separated rule names or "" |
| status | str | SubmissionStatus.value |

---

## 6. decisions.csv Schema

| Column | Type | Notes |
|---|---|---|
| decision_id | str | UUID4 |
| submission_id | str | FK to submissions.csv |
| timestamp | str | ISO 8601 |
| action | str | "approve" / "reject" |
| comment | str | Mandatory, never blank |

---

## 7. rules.json Schema

Designed for extensibility: global rules apply to all submissions; `type_rules` apply per
expense type on top of global rules. Adding a new expense type requires only adding a key
under `type_rules` — no code changes.

```json
{
  "_comment": "All monetary values in THB. Days are calendar days.",

  "global": {
    "fuzzy_match_threshold": 80,
    "amount_tolerance_thb": 0.01,
    "amount_limit_thb": 50000,
    "receipt_age_limit_days": 365,
    "confidence_threshold": 0.80,
    "supported_expense_types": ["travel", "meal", "accommodation", "office_supplies", "other"]
  },

  "type_rules": {
    "meal": {
      "_comment": "Placeholder — not enforced in sandbox phase",
      "amount_limit_thb": 500
    },
    "travel": {
      "_comment": "Placeholder — not enforced in sandbox phase"
    },
    "accommodation": {
      "_comment": "Placeholder — not enforced in sandbox phase"
    },
    "office_supplies": {
      "_comment": "Placeholder — not enforced in sandbox phase"
    },
    "other": {
      "_comment": "Placeholder — not enforced in sandbox phase"
    }
  }
}
```

**RulesEngine contract:** Load global rules first. If submission has an `expense_type` key
that exists in `type_rules`, merge type-specific overrides on top of global values. Type
rules override global rules for the same key. This allows per-type caps without touching
global rules.

---

## 8. Module Specifications

### 8.1 src/models/submission.py

```
Classes:
  SubmissionStatus(enum.Enum)
  ExpenseSubmission(dataclass)

No methods — pure data containers.
```

### 8.2 src/models/decision.py

```
Classes:
  DecisionAction(enum.Enum)
  ApproverDecision(dataclass)
  AuditEntry(dataclass)

No methods — pure data containers.
```

### 8.3 src/ocr/ocr_router.py

```
Functions:
  route_file(file_path: Path) -> InvoiceRecord
    - Validates file extension
    - Calls GroqClient().extract(file_path)
    - Raises OcrRouterError on unsupported extension
    - Returns InvoiceRecord from GroqClient

Exceptions:
  OcrRouterError(Exception)
```

### 8.4 src/parsers/reconciler.py

```
Classes:
  FieldMatchResult(dataclass)
    claimed: Any
    ocr_value: Any
    matched: Optional[bool]   # None if OCR value was None (cannot compare)
    match_type: str            # "exact" / "fuzzy" / "tolerance" / "date"

  ReconciliationResult(dataclass)
    receipt_number: FieldMatchResult
    vendor: FieldMatchResult
    date: FieldMatchResult
    excl_vat: FieldMatchResult
    vat_7pct: FieldMatchResult
    incl_vat: FieldMatchResult
    all_matched: bool          # True only if all 6 fields matched (no None)

Functions / Class Reconciler:
  class Reconciler:
    def reconcile(
        self,
        submission: ExpenseSubmission,
        ocr: InvoiceRecord,
        rules: dict,
    ) -> ReconciliationResult

    def _match_exact(self, claimed: str, ocr_value: Optional[str]) -> FieldMatchResult
    def _match_fuzzy(self, claimed: str, ocr_value: Optional[str], threshold: int) -> FieldMatchResult
    def _match_amount(self, claimed: float, ocr_value: Optional[float], tolerance: float) -> FieldMatchResult
    def _match_date(self, claimed: str, ocr_value: Optional[str]) -> FieldMatchResult
```

### 8.5 src/rules/rules_engine.py

```
Functions:
  load_rules(rules_path: Path) -> dict
    - Reads rules.json
    - Returns merged dict for the given expense_type
    - Raises RulesLoadError if file missing or invalid JSON

  class RulesEngine:
    def __init__(self, rules_path: Path) -> None

    def get_rules(self, expense_type: str) -> dict
      - Returns global rules merged with type_rules[expense_type] (if exists)
      - Type rules override global rules for same key

    def evaluate(
        self,
        submission: ExpenseSubmission,
        reconciliation: ReconciliationResult,
        existing_submission_ids: list[str],
    ) -> list[str]
      - Applies all global rules (+ type rules if applicable)
      - Returns list of triggered rule names
      - Rules checked:
          "all_fields_match"       — all 6 matched (route to pending_approval)
          "field_mismatch"         — any field failed reconciliation
          "duplicate_invoice"      — claimed_receipt_number in existing_submission_ids
          "old_receipt"            — parsed date older than receipt_age_limit_days
          "high_amount"            — claimed_incl_vat > amount_limit_thb
          "unreadable_invoice"     — all 6 OCR fields are None
          "high_uncertainty"       — ocr confidence < confidence_threshold (dormant)

    def determine_status(self, triggered_rules: list[str]) -> SubmissionStatus
      - "rejected"         if "duplicate_invoice" or "unreadable_invoice" in triggered
      - "pending_approval" if "all_fields_match" in triggered (and no rejection rules)
      - "pending_review"   otherwise

Exceptions:
  RulesLoadError(Exception)
```

### 8.6 src/exporters/csv_exporter.py

```
class CsvExporter:
  SUBMISSIONS_PATH: ClassVar[Path] = Path("data/submissions.csv")
  DECISIONS_PATH: ClassVar[Path] = Path("data/decisions.csv")

  def save_submission(self, submission: ExpenseSubmission) -> None
    - Appends one row to submissions.csv
    - Creates file with header if not exists

  def save_decision(self, decision: ApproverDecision) -> None
    - Appends one row to decisions.csv
    - Creates file with header if not exists

  def load_submissions(self) -> list[ExpenseSubmission]
    - Reads submissions.csv, returns list (empty list if file missing)

  def load_decisions(self) -> list[ApproverDecision]
    - Reads decisions.csv, returns list (empty list if file missing)

  def get_pending_submissions(self) -> list[AuditEntry]
    - Returns all submissions without a corresponding decision
    - Joins submissions + decisions on submission_id

  def get_submission_ids(self) -> list[str]
    - Returns list of all claimed_receipt_numbers in submissions.csv
    - Used by RulesEngine for duplicate detection
```

### 8.7 src/exporters/audit_logger.py

```
class AuditLogger:
  def __init__(self, log_path: Path) -> None

  def log_submission(self, entry: AuditEntry) -> None
    - Writes human-readable multi-line audit block to app.log
    - Includes: submission_id, timestamp, employee, all claimed/OCR values,
      match results, rules triggered, status

  def log_decision(self, entry: AuditEntry) -> None
    - Appends approver action block to app.log
    - Includes: decision_id, submission_id, action, comment, timestamp
```

### 8.8 src/utils/file_handler.py

```
UPLOAD_DIR: Path = Path("temp/uploads")

def save_uploaded_file(uploaded_file: Any, submission_id: str) -> Path
  - Saves Streamlit UploadedFile to UPLOAD_DIR/<submission_id>_<original_filename>
  - Creates UPLOAD_DIR if it does not exist
  - Returns absolute Path to saved file

def cleanup_upload(file_path: Path) -> None
  - Deletes the file at file_path if it exists
  - Silent on FileNotFoundError
```

### 8.9 src/pipeline.py

```
class ExpensePipeline:
  def __init__(self, rules_path: Path = Path("src/rules/rules.json")) -> None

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
  ) -> AuditEntry
    - Orchestrates: save upload → OCR → reconcile → rules → save CSV → log audit
    - Returns AuditEntry for immediate UI rendering
    - Does NOT call Streamlit — pure business logic only

  def record_decision(
      self,
      submission_id: str,
      action: DecisionAction,
      comment: str,
  ) -> AuditEntry
    - Saves ApproverDecision to decisions.csv
    - Logs decision to audit trail
    - Returns updated AuditEntry
```

### 8.10 app.py

```
Streamlit entry point. Two-page navigation via st.sidebar.radio:
  - "Submit Expense"   → calls _render_employee_view()
  - "Approver Queue"   → calls _render_approver_view()

Functions:
  def main() -> None
  def _render_employee_view(pipeline: ExpensePipeline) -> None
  def _render_approver_view(pipeline: ExpensePipeline) -> None

Layout rules:
  Employee view: st.columns([1, 1]) — invoice image left, claim form right
  Color coding: st.success (green) / st.error (red) per field match result
  Approver view: table of pending submissions; expand each to see full detail
```

---

## 9. Class Diagram

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                            MODELS LAYER                                      │
│                                                                               │
│  InvoiceRecord (dataclass)          ExpenseSubmission (dataclass)            │
│  ─────────────────────────          ──────────────────────────────           │
│  filename: str                      submission_id: str                        │
│  receipt_number: Optional[str]      timestamp: str                            │
│  vendor: Optional[str]              employee_name: str                        │
│  date: Optional[str]                expense_type: str                         │
│  excl_vat: Optional[float]          invoice_filename: str                     │
│  vat_7pct: Optional[float]          claimed_* (6 fields)                     │
│  incl_vat: Optional[float]          ocr_* (6 fields, Optional)               │
│  status: ProcessingStatus           match_* (6 fields, Optional[bool])       │
│  confidence: Optional[float]        rules_triggered: str                     │
│                                     status: SubmissionStatus                  │
│  ApproverDecision (dataclass)       AuditEntry (dataclass)                   │
│  ────────────────────────────       ───────────────────────                  │
│  decision_id: str                   submission: ExpenseSubmission             │
│  submission_id: str                 decision: Optional[ApproverDecision]     │
│  timestamp: str                                                               │
│  action: DecisionAction                                                       │
│  comment: str                                                                 │
└─────────────────────────────────────────────────────────────────────────────┘
                                        │
                    ┌───────────────────┼───────────────────┐
                    ▼                   ▼                   ▼
┌──────────────────────┐  ┌─────────────────────┐  ┌──────────────────────┐
│     OCR LAYER        │  │   PARSERS LAYER      │  │   RULES LAYER        │
│                      │  │                      │  │                      │
│  GroqClient          │  │  Reconciler          │  │  RulesEngine         │
│  ─────────────       │  │  ────────────        │  │  ─────────────       │
│  extract(Path)       │  │  reconcile(...)      │  │  get_rules(type)     │
│  → InvoiceRecord     │  │  → Reconciliation    │  │  evaluate(...)       │
│                      │  │    Result            │  │  → list[str]         │
│  OcrRouter           │  │                      │  │  determine_status()  │
│  ──────────          │  │  DateNormalizer       │  │  → SubmissionStatus  │
│  route_file(Path)    │  │  VatValidator         │  │                      │
│  → InvoiceRecord     │  │                      │  │  load_rules(Path)    │
│                      │  │  FieldMatchResult     │  │  → dict              │
└──────────────────────┘  │  Reconciliation       │  └──────────────────────┘
                          │  Result               │
                          └─────────────────────┘
                                        │
                    ┌───────────────────┼───────────────────┐
                    ▼                   ▼                   ▼
┌──────────────────────┐  ┌─────────────────────┐  ┌──────────────────────┐
│   EXPORTERS LAYER    │  │    UTILS LAYER       │  │   PIPELINE           │
│                      │  │                      │  │                      │
│  CsvExporter         │  │  get_logger()        │  │  ExpensePipeline     │
│  ─────────────       │  │  ApiLogger           │  │  ─────────────────   │
│  save_submission()   │  │  save_uploaded_file()│  │  run(...)            │
│  save_decision()     │  │  cleanup_upload()    │  │  → AuditEntry        │
│  load_submissions()  │  │                      │  │  record_decision()   │
│  load_decisions()    │  │                      │  │  → AuditEntry        │
│  get_pending()       │  │                      │  │                      │
│  get_submission_ids()│  │                      │  │                      │
│                      │  │                      │  │                      │
│  AuditLogger         │  │                      │  │                      │
│  ─────────────       │  │                      │  │                      │
│  log_submission()    │  │                      │  │                      │
│  log_decision()      │  │                      │  │                      │
└──────────────────────┘  └─────────────────────┘  └──────────────────────┘
                                        │
                                        ▼
                          ┌─────────────────────┐
                          │      app.py          │
                          │   (Streamlit UI)     │
                          │                      │
                          │  main()              │
                          │  _render_employee()  │
                          │  _render_approver()  │
                          └─────────────────────┘
```

---

## 10. Data Flow

### 10.1 Employee Submission Flow

```
[Employee]
    │
    ├─ Uploads invoice file (JPG/PNG/WEBP/PDF)
    ├─ Fills 6 mandatory fields + employee_name + expense_type
    └─ Clicks Submit
         │
         ▼
[app.py → _render_employee_view()]
    ├─ Block if any field is blank (UI validation, before OCR call)
    └─ Call pipeline.run(...)
         │
         ▼
[pipeline.py → ExpensePipeline.run()]
    ├─ 1. file_handler.save_uploaded_file() → temp/uploads/<id>_<filename>
    ├─ 2. ocr_router.route_file(path) → InvoiceRecord
    │       └─ GroqClient.extract() → InvoiceRecord (with retry logic)
    ├─ 3. Check unreadable: if all 6 OCR fields None → trigger "unreadable_invoice"
    ├─ 4. reconciler.reconcile(submission, ocr, rules) → ReconciliationResult
    │       ├─ receipt_number: exact match
    │       ├─ vendor: fuzzy match (thefuzz, threshold from rules.json)
    │       ├─ date: DateNormalizer.normalize() both sides, then exact match
    │       ├─ excl_vat: amount match (±0.01 THB tolerance)
    │       ├─ vat_7pct: amount match (±0.01 THB tolerance)
    │       └─ incl_vat: amount match (±0.01 THB tolerance)
    ├─ 5. rules_engine.evaluate(submission, reconciliation, existing_ids) → list[str]
    │       ├─ Apply global rules
    │       ├─ Apply type_rules[expense_type] overrides
    │       └─ Return triggered rule names
    ├─ 6. rules_engine.determine_status(triggered) → SubmissionStatus
    ├─ 7. Build ExpenseSubmission with all fields populated
    ├─ 8. csv_exporter.save_submission(submission)
    ├─ 9. audit_logger.log_submission(audit_entry)
    ├─ 10. file_handler.cleanup_upload(temp_path)
    └─ Return AuditEntry → app.py renders color-coded result
```

### 10.2 Approver Flow

```
[Approver]
    └─ Opens "Approver Queue" page
         │
         ▼
[app.py → _render_approver_view()]
    └─ csv_exporter.get_pending_submissions() → list[AuditEntry]
         ├─ Renders each submission: invoice image + claimed vs OCR + mismatch detail
         └─ Approver selects action + enters comment → clicks Approve/Reject
              │
              ▼
         pipeline.record_decision(submission_id, action, comment)
              ├─ Build ApproverDecision
              ├─ csv_exporter.save_decision(decision)
              └─ audit_logger.log_decision(entry)
```

---

## 11. Logging Contract

### 11.1 app.log (general application log)

- Logger name: `"invoice_reader"` (inherited from logger.py — reused as-is)
- File handler: level=INFO, path=`logs/app.log`
- Console handler: level=WARNING
- Managed by `get_logger()` from `src/utils/logger.py`

AuditLogger writes structured blocks to this file via the same logger at INFO level:

```
[2026-05-01T10:15:32] SUBMISSION submission_id=abc123
  employee=Nawa Pongsak  expense_type=travel
  claimed: receipt_number=INV-001 vendor=Acme date=01/05/2026 excl=1000.00 vat=70.00 incl=1070.00
  ocr:     receipt_number=INV-001 vendor=Acme Co. date=01/05/2026 excl=1000.00 vat=70.00 incl=1070.00
  match:   receipt_number=True vendor=True date=True excl=True vat=True incl=True
  rules_triggered: all_fields_match
  status: pending_approval
```

### 11.2 api_calls.log (Groq API audit)

- Managed by `ApiLogger` from `src/utils/api_logger.py` (inherited — reused as-is)
- Written by `GroqClient.extract()` — one line per attempt
- Format (inherited):
  ```
  [YYYY-MM-DD HH:MM:SS] filename=<name> response_time=<sec>s status=<code> cost_units=0 exit_code=<code> error=<msg>
  ```

---

## 12. Architectural Rules and Constraints

1. **Copied files are immutable.** `groq_client.py`, `date_normalizer.py`, `vat_validator.py`, `invoice.py`, `api_logger.py`, `logger.py` — zero modifications.

2. **No Streamlit imports in business logic.** `pipeline.py` and all `src/` modules must not import `streamlit`. Only `app.py` imports streamlit.

3. **No hardcoded thresholds.** All configurable values (fuzzy threshold, amount limit, age limit, confidence threshold) must be read from `rules.json` via `RulesEngine`.

4. **No hardcoded API keys.** `GROQ_API_KEY` is always read from the environment via `python-dotenv`.

5. **Rules applied in order:** Global rules first, then type-specific overrides. Type rules may only override keys that exist in global rules — they cannot introduce new rule types.

6. **RulesEngine is stateless between calls** except for the loaded rules dict (loaded once at `__init__`).

7. **CSV is append-only.** `save_submission()` and `save_decision()` never modify existing rows — only append.

8. **Duplicate detection is by `claimed_receipt_number`**, not `submission_id`. A submission ID is always unique; an invoice number may be re-submitted fraudulently.

9. **All monetary values are `float` in memory and in CSV.** Never cast to `int` or `str` for arithmetic.

10. **`ExpensePipeline.run()` is the single entry point** for submission processing. `app.py` must not call OCR, reconciler, or rules engine directly.

11. **Confidence check is dormant.** The `high_uncertainty` rule must be coded but must not block or flag submissions (Groq returns `None` for confidence). Activate only when switching to an API that returns per-word confidence.

12. **`expense_type` is always written to CSV** even if type-specific rules are not yet active.

---

## 13. requirements.txt Content

```
streamlit>=1.32.0
groq>=0.9.0
pymupdf>=1.24.0
thefuzz>=0.22.1
python-levenshtein>=0.25.0
python-dotenv>=1.0.0
```

---

## 14. Developer Checklist

Before marking any module DONE, verify:

- [ ] All function signatures match this SPEC exactly (names, param types, return types)
- [ ] All copied files are unmodified (hash-check against invoice-reader-API originals)
- [ ] No hardcoded thresholds — all values sourced from `rules.json` via `RulesEngine`
- [ ] No Streamlit imports outside `app.py`
- [ ] `expense_type` field present in all submission objects and CSV rows
- [ ] `rules.json` has both `global` and `type_rules` sections
- [ ] `data/`, `logs/`, `temp/uploads/` directories created at runtime if missing
- [ ] `submissions.csv` and `decisions.csv` created with headers if missing
- [ ] `high_uncertainty` rule coded but dormant
- [ ] All docstrings complete (EN + TH)
- [ ] `requirements.txt` pinned to minimum versions
- [ ] `.env.example` contains `GROQ_API_KEY=` placeholder only
- [ ] `.gitignore` excludes `.env`, `data/*.csv`, `logs/*.log`, `temp/`

---

## 15. Design Decisions

The following decisions were made where REQUIREMENTS.md left ambiguity:

**DD-001: Employee name field**
REQUIREMENTS.md does not specify an employee name field in the submission form. Added
`employee_name` as a mandatory form field (free text). Required for the approver queue to
identify who submitted. Alternative (employee ID) deferred to authenticated phase.

**DD-002: Approver image display**
REQUIREMENTS.md specifies approver sees invoice image, but uploaded files are not
persisted long-term. Decision: uploaded files are saved to `temp/uploads/` and NOT
deleted until after the approver takes action. `file_handler.cleanup_upload()` is called
by `record_decision()`, not by `run()`.

**DD-003: Unreadable invoice routing**
REQUIREMENTS.md says "specific error — ask user to re-upload". Decision: status is set to
`REJECTED` immediately (not queued for approver) to avoid cluttering the approver queue
with unprocessable submissions. User sees error message in UI with guidance to re-upload.

**DD-004: Logger name reuse**
`logger.py` uses logger name `"invoice_reader"` from the reference project. The logger
name is reused as-is (file is copied unchanged). The app.log file name is changed from
`error.log` (reference project) to `app.log` to reflect broader use. This is controlled
in `app.py` at startup by adding a FileHandler pointing to `logs/app.log`.

**DD-005: thefuzz ratio function**
`thefuzz` provides multiple ratio functions (ratio, partial_ratio, token_sort_ratio).
Decision: use `fuzz.ratio()` for vendor matching — direct string similarity. If Thai
character OCR errors cause consistent failures, `token_sort_ratio` can be swapped in
without changing the interface.

**DD-006: Streamlit multi-page via sidebar radio**
REQUIREMENTS.md does not specify Streamlit navigation method. Decision: single `app.py`
file with `st.sidebar.radio` toggle between Employee and Approver views. This avoids
Streamlit's multi-page file structure which adds complexity without benefit at this scale.

**DD-007: `python-levenshtein` as optional speedup**
`thefuzz` works without `python-levenshtein` but is slower. Including it in
`requirements.txt` for consistent performance. It is not imported directly — `thefuzz`
discovers it automatically.
