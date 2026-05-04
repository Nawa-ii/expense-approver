# REQUIREMENTS.md — Expense Approver System
**Version:** 1.0.0
**Date:** 2026-05-01
**Status:** DRAFT — Pending Arch review

---

## 1. Project Overview

The Expense Approver is a web application that allows employees to submit expense
reimbursement claims by uploading an invoice and entering their claimed values.
The system uses OCR (Groq Vision API) to extract values from the invoice, compares
them against the employee's claim, applies business rules, and routes the submission
to an approver queue.

This project is a new system in a new folder. It reuses selected components from
the invoice-reader-API project (see Section 4).

---

## 2. OCR Layer (Inherited from Invoice Reader API)

### Engine
- **Groq Vision API** — model: `meta-llama/llama-4-scout-17b-16e-instruct`
- Free tier, no credit card required
- API key: `GROQ_API_KEY` via `.env`

### Supported Formats
- JPG, JPEG, PNG, WEBP, PDF
- PDF: page 1 converted to PNG at 200 DPI via pymupdf before sending to Groq

### Extracted Fields
| Field | Type | Notes |
|---|---|---|
| receipt_number | str or null | Prefers field labeled as invoice/receipt number |
| vendor | str or null | Thai legal name preferred; null if not visible |
| date | str or null | DD/MM/YYYY CE (Buddhist Era auto-converted) |
| excl_vat | float or null | Null if no explicit VAT breakdown visible |
| vat_7pct | float or null | Null if no explicit VAT breakdown visible |
| incl_vat | float or null | Always the largest amount |

### Known Limitations
- Groq returns **no confidence score** — confidence field is always None
- Vendor accuracy ~44% (weakest field)
- Thai character-level OCR errors on some invoices (cannot be fixed via prompt)
- VAT-exempt invoices may return null for vat_7pct even when GT is 0.00

### Confidence Threshold (Placeholder)
- A confidence threshold check must be implemented in the reconciliation engine
- If OCR confidence < threshold → trigger "High Uncertainty" warning
- Currently dormant (Groq returns no score) — activate when switching to an API
  that returns per-word confidence scores
- Threshold value: configurable in `rules.json`

---

## 3. Functional Requirements

### 3.1 Employee Submission Flow
1. Employee uploads invoice file (JPG, JPEG, PNG, WEBP, PDF)
2. Employee fills in claim form with 6 mandatory fields:
   - Invoice Number
   - Vendor
   - Date
   - Amount excl. VAT
   - VAT 7%
   - Total incl. VAT
3. All 6 fields are mandatory — blank submission is blocked
4. System runs OCR on the uploaded invoice
5. System compares claimed values vs OCR-extracted values
6. System applies business rules
7. Result is routed: auto-flag for review OR confirm click for approver

### 3.2 Data Reconciliation Engine
Compare each claimed field against OCR-extracted value using the following logic:

| Field | Match Type | Threshold |
|---|---|---|
| Invoice Number | Exact match | 100% |
| Total Amount (incl_vat) | Exact match with tolerance | ±0.01 THB |
| Vendor | Fuzzy match | ≥ 80% similarity |
| Date | Normalize to ISO first, then exact match | 100% after normalization |
| excl_vat | Exact match with tolerance | ±0.01 THB |
| vat_7pct | Exact match with tolerance | ±0.01 THB |

### 3.3 Validation Rules (rules.json — configurable)

| Rule | Trigger | Action |
|---|---|---|
| All fields match | All 6 fields pass reconciliation | Route to approver — one-click confirm |
| Any field mismatch | Any field fails reconciliation | Flag for review + show user what is wrong |
| Duplicate invoice | Same invoice number already submitted | Reject immediately |
| Old receipt | Invoice date older than 1 year | Flag for extra review (not reject) |
| High amount | Claim exceeds configured limit | Flag for extra review |
| Blurry/unreadable | OCR returns all null fields | Specific error — ask user to re-upload |
| High uncertainty | OCR confidence below threshold | Warning displayed (dormant until API supports it) |

### 3.4 Audit Trail
Every submission attempt must be logged with:
- Timestamp
- Employee-submitted values (all 6 fields)
- OCR-extracted values (all 6 fields)
- Field-by-field match result
- Business rules triggered
- Final routing decision (flagged / confirmed / rejected)
- Approver action + comment (if actioned)

### 3.5 Approver Queue
- Approver sees all flagged submissions in a queue
- Each submission shows: invoice image, claimed values, OCR values, mismatch details,
  business rules triggered
- Approver actions: **Approve** or **Reject** with mandatory comment
- Action is logged to audit trail

---

## 4. Reused Components (from invoice-reader-API)

Copy these files into the new project — do not modify the originals:

| File | Purpose |
|---|---|
| `src/ocr/groq_client.py` | Groq Vision wrapper (PDF→PNG + extraction) |
| `src/parsers/date_normalizer.py` | Date normalization (DD/MM/YYYY, Buddhist Era) |
| `src/parsers/vat_validator.py` | VAT sanity check |
| `src/models/invoice.py` | InvoiceRecord model |
| `src/utils/api_logger.py` | API call audit logging |
| `src/utils/logger.py` | General logger |
| `agents/` | Arch, Dev, Revy profiles |

---

## 5. UI/UX Requirements

### 5.1 Employee View
- Upload invoice + fill in claim form on one screen
- Side-by-side layout: invoice image on left, form on right
- Color coding on submission result:
  - **Green** = field matched
  - **Red** = field mismatched
- Clear error messages telling the user exactly which field is wrong and what OCR detected

### 5.2 Approver View
- Flagged submission queue
- Side-by-side: invoice image + claimed vs OCR values with color coding
- Approve / Reject buttons with mandatory comment field

---

## 6. Technical Requirements

### 6.1 Storage
- CSV files for submissions and decisions (sandbox phase, no database)
- Separate files: `submissions.csv`, `decisions.csv`

### 6.2 Business Rules Configuration
- All thresholds and limits stored in `rules.json` — not hardcoded
- Example keys: `fuzzy_match_threshold`, `amount_limit`, `receipt_age_limit_days`,
  `confidence_threshold`

### 6.3 Error Handling
- Blurry/unreadable invoice (all OCR fields null) → specific user-facing error
- Mandatory fields blank → block form submission before OCR call
- API key missing → clear error message
- Groq API failure → retry logic (inherited from groq_client.py)

### 6.4 Framework
- **Streamlit** (same as invoice-reader-API)
- No login/authentication (sandbox phase)

### 6.5 Dependencies
- Reuse: `groq`, `pymupdf`, `python-dotenv`, `thefuzz` (fuzzy matching)
- New: any additional libraries Arch deems necessary

---

## 7. Out of Scope (Sandbox Phase)
- User authentication / login
- Email notifications
- Database (use CSV)
- VAT-required enforcement (not all vendors are VAT-registered)
- Receipt age hard rejection (flag only)

---

## 8. Future Phase Notes (Design for Extensibility)

### 8.1 Expense Types with Type-Specific Rules
In a future phase, submissions will be categorized by expense type
(e.g. travel, meal, accommodation, office supplies). Each type may have
its own additional validation rules (e.g. meal expenses capped at 500 THB,
travel requires flight/hotel receipt).

**Arch must design with this in mind:**
- `submissions.csv` should include an `expense_type` field from day one
- `rules.json` should support a `type_rules` section keyed by expense type
  alongside the existing global rules
- The rules engine must be structured to apply global rules first,
  then type-specific rules on top

No type-specific rules need to be implemented in the sandbox phase —
just ensure the architecture supports adding them without refactoring.
