"""
app.py
======
Streamlit entry point for the Expense Approver system.

EN:
    Single-file Streamlit app with two views toggled via sidebar radio:
      - "Submit Expense"  → Employee submission form
      - "Approver Queue"  → Approver review and decision interface

    This is the ONLY file that imports streamlit.
    All business logic is delegated to ExpensePipeline.
    UI state is managed via st.session_state.

    Startup sequence:
      1. Instantiate ExpensePipeline (loads rules.json, sets up logging)
      2. Render sidebar navigation
      3. Render selected view

    Layout:
      Employee view: st.columns([1, 1]) — invoice image left, form right
      Approver view: Expandable list of pending AuditEntry objects

TH:
    Streamlit app ไฟล์เดียวที่มีสองมุมมองสลับกันผ่าน sidebar radio:
      - "Submit Expense"  → ฟอร์มส่ง submission ของพนักงาน
      - "Approver Queue"  → อินเทอร์เฟซ review และ decision ของผู้อนุมัติ

    นี่คือไฟล์เดียวที่ import streamlit
    Business logic ทั้งหมดมอบหมายให้ ExpensePipeline
    UI state จัดการผ่าน st.session_state

    ลำดับ startup:
      1. สร้าง instance ExpensePipeline (โหลด rules.json, ตั้งค่า logging)
      2. Render sidebar navigation
      3. Render view ที่เลือก

    Layout:
      Employee view: st.columns([1, 1]) — รูปภาพใบแจ้งหนี้ซ้าย, ฟอร์มขวา
      Approver view: รายการ AuditEntry ที่ pending แบบ expandable
"""

from __future__ import annotations

import io
from pathlib import Path

import openpyxl
import openpyxl.styles
import pandas as pd
import streamlit as st

from src.models.decision import DecisionAction
from src.pipeline import ExpensePipeline

# ── Design system CSS (Mint Breeze) ──────────────────────────────────────────
_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600&family=DM+Mono:wght@400&display=swap');

/* ── Global reset ── */
html, body, [class*="css"] {
    font-family: 'DM Sans', sans-serif;
    font-size: 13px;
    font-weight: 400;
}

/* ── Page background ── */
.stApp {
    background-color: #F0FFF8;
}

/* ── Sidebar ── */
[data-testid="stSidebar"] {
    background-color: #C8F5E4 !important;
    border-right: 0.5px solid #96E8CC !important;
    min-width: 200px !important;
    max-width: 200px !important;
}
[data-testid="stSidebar"] * {
    font-family: 'DM Sans', sans-serif !important;
}

/* Sidebar title */
[data-testid="stSidebar"] .stMarkdown h1,
[data-testid="stSidebar"] h1 {
    font-size: 13px !important;
    font-weight: 600 !important;
    color: #12826A !important;
}

/* Sidebar radio items */
[data-testid="stSidebar"] [role="radiogroup"] label {
    font-size: 13px !important;
    font-weight: 400 !important;
    padding: 6px 10px 6px 14px !important;
    border-radius: 6px !important;
    display: block !important;
    transition: background 0.15s ease !important;
}
[data-testid="stSidebar"] [role="radiogroup"] label:hover {
    background-color: #B0EDDA !important;
}
/* Active nav item — left accent bar */
[data-testid="stSidebar"] [role="radiogroup"] label[data-checked="true"],
[data-testid="stSidebar"] [role="radiogroup"] input:checked + div {
    border-left: 3px solid #28B38A !important;
    color: #12826A !important;
    font-weight: 600 !important;
    background-color: #A8EDD5 !important;
}

/* ── Main content padding ── */
.main .block-container {
    padding: 28px 28px 28px 28px !important;
    max-width: 100% !important;
}

/* ── Page titles ── */
h1 {
    font-size: 20px !important;
    font-weight: 600 !important;
    letter-spacing: -0.02em !important;
    color: #0A5C46 !important;
}

/* ── Subheaders / section labels ── */
h2, h3 {
    font-size: 11px !important;
    font-weight: 600 !important;
    text-transform: uppercase !important;
    letter-spacing: 0.07em !important;
    color: #12826A !important;
}

/* ── Form labels ── */
label, .stTextInput label, .stNumberInput label,
.stSelectbox label, .stTextArea label, .stFileUploader label {
    font-size: 12px !important;
    font-weight: 500 !important;
    color: #1A4A3A !important;
}

/* ── Inputs: text, number, select ── */
input[type="text"], input[type="number"], textarea,
.stTextInput input, .stNumberInput input,
.stSelectbox [data-baseweb="select"] > div {
    height: 34px !important;
    border-radius: 8px !important;
    border: 0.5px solid #96E8CC !important;
    background-color: #F0FFF8 !important;
    font-family: 'DM Sans', sans-serif !important;
    font-size: 13px !important;
    transition: border-color 0.15s ease, box-shadow 0.15s ease !important;
}
textarea {
    height: auto !important;
    min-height: 80px !important;
}
input[type="text"]:focus, input[type="number"]:focus, textarea:focus,
.stTextInput input:focus, .stNumberInput input:focus {
    border-color: #28B38A !important;
    box-shadow: 0 0 0 3px #28B38A22 !important;
    outline: none !important;
}

/* ── Primary / submit button ── */
.stButton > button[kind="primaryFormSubmit"],
.stButton > button[kind="primary"],
.stFormSubmitButton > button {
    background-color: #28B38A !important;
    color: #FFFFFF !important;
    font-family: 'DM Sans', sans-serif !important;
    font-weight: 600 !important;
    font-size: 13px !important;
    border: none !important;
    border-radius: 8px !important;
    width: 100% !important;
    height: 38px !important;
    transition: background-color 0.15s ease !important;
}
.stButton > button[kind="primaryFormSubmit"]:hover,
.stButton > button[kind="primary"]:hover,
.stFormSubmitButton > button:hover {
    background-color: #12826A !important;
}

/* Secondary buttons */
.stButton > button:not([kind="primary"]):not([kind="primaryFormSubmit"]) {
    border-radius: 8px !important;
    border: 0.5px solid #96E8CC !important;
    font-family: 'DM Sans', sans-serif !important;
    font-size: 13px !important;
}

/* ── Upload zone ── */
[data-testid="stFileUploadDropzone"] {
    border: 1.5px dashed #96E8CC !important;
    border-radius: 8px !important;
    background-color: #F0FFF8 !important;
    transition: border-color 0.15s ease !important;
}
[data-testid="stFileUploadDropzone"]:hover {
    border-color: #28B38A !important;
}

/* ── Panels / cards (columns used as panels) ── */
[data-testid="column"] {
    background-color: #FFFFFF;
    border: 0.5px solid #C8F5E4;
    border-radius: 12px;
    padding: 18px !important;
}

/* ── Badge ── */
.mint-badge {
    display: inline-block;
    background-color: #C8F5E4;
    color: #12826A;
    border-radius: 6px;
    padding: 2px 8px;
    font-size: 11px;
    font-weight: 600;
}

/* ── Total incl. VAT display box ── */
.total-box {
    background-color: #C8F5E4;
    border-radius: 8px;
    padding: 8px 12px;
    font-family: 'DM Mono', monospace;
    font-size: 15px;
    font-weight: 400;
    color: #0A5C46;
    text-align: right;
    margin-top: 4px;
}
.total-label {
    font-size: 12px;
    font-weight: 500;
    color: #1A4A3A;
    margin-bottom: 2px;
}

/* ── DM Mono for financial values in results ── */
code {
    font-family: 'DM Mono', monospace !important;
}
</style>
"""


def main() -> None:
    """
    Streamlit application entry point.

    EN:
        Configures page layout.
        Instantiates ExpensePipeline (cached via st.session_state to avoid re-init).
        Renders sidebar navigation.
        Calls _render_employee_view() or _render_approver_view() based on selection.

    TH:
        กำหนดค่า page layout
        สร้าง instance ExpensePipeline (cache ผ่าน st.session_state เพื่อหลีกเลี่ยง re-init)
        Render sidebar navigation
        เรียก _render_employee_view() หรือ _render_approver_view() ตามที่เลือก
    """
    st.set_page_config(
        page_title="Expense Approver",
        page_icon="🧾",
        layout="wide",
    )

    # Inject Mint Breeze design system CSS
    st.markdown(_CSS, unsafe_allow_html=True)

    # Cache pipeline in session state to avoid re-init on every rerun
    if "pipeline" not in st.session_state:
        st.session_state.pipeline = ExpensePipeline()
    pipeline: ExpensePipeline = st.session_state.pipeline

    st.sidebar.title("Expense Approver")
    page = st.sidebar.radio(
        "Navigation",
        options=[
            "📝 Submit Expense",
            "✅ Approver Queue",
            "📥 Batch Import",
            "📊 Report",
        ],
        index=0,
    )

    if page == "📝 Submit Expense":
        _render_employee_view(pipeline)
    elif page == "✅ Approver Queue":
        _render_approver_view(pipeline)
    elif page == "📥 Batch Import":
        _render_batch_import_view(pipeline)
    else:
        _render_report_view()


def _render_employee_view(pipeline: ExpensePipeline) -> None:
    """
    Render the employee expense submission form.

    EN:
        Layout: st.columns([1, 1])
          Left column:  uploaded invoice image preview
          Right column: form with inputs (employee_name, expense_type, 6 invoice fields)

        incl_vat is auto-calculated from excl_vat + vat_7pct (not user-editable).

        Validation (before OCR call):
          - All required fields must be non-empty / non-zero
          - If any blank: show st.error and stop — do not call pipeline.run()

        After pipeline.run():
          - Show field-by-field result with color coding:
              st.success(field) if matched=True
              st.error(field)   if matched=False
              st.warning(field) if matched=None (OCR field was None)
          - Show all triggered rules
          - Show final routing status

    TH:
        Layout: st.columns([1, 1])
          คอลัมน์ซ้าย:  preview รูปภาพใบแจ้งหนี้ที่อัปโหลด
          คอลัมน์ขวา: ฟอร์มพร้อม input (employee_name, expense_type, 6 ฟิลด์ใบแจ้งหนี้)

        incl_vat คำนวณอัตโนมัติจาก excl_vat + vat_7pct (ผู้ใช้ไม่สามารถแก้ไขได้)

        Validation (ก่อนเรียก OCR):
          - ทุกฟิลด์ที่จำเป็นต้องไม่ว่าง / ไม่เป็นศูนย์
          - หากว่าง: แสดง st.error และหยุด — ไม่เรียก pipeline.run()

        หลัง pipeline.run():
          - แสดงผลแต่ละฟิลด์พร้อม color coding ตามที่ระบุ
          - แสดงกฎที่ triggered ทั้งหมด
          - แสดง routing status สุดท้าย

    Args:
        pipeline (ExpensePipeline): Shared pipeline instance from main().
    """
    st.title("Submit Expense")

    col_img, col_form = st.columns([1, 1])

    with col_img:
        st.subheader("Invoice Preview")
        uploaded_file = st.file_uploader(
            "Upload invoice (JPG, PNG, WEBP, PDF)",
            type=["jpg", "jpeg", "png", "webp", "pdf"],
        )
        if uploaded_file is not None:
            if uploaded_file.type == "application/pdf":
                st.info("PDF uploaded — OCR will process page 1.")
            else:
                st.image(uploaded_file, use_column_width=True)

    with col_form:
        st.subheader("Claim Details")
        with st.form("expense_form"):
            employee_name = st.text_input("Employee Name (optional)")
            expense_type = st.selectbox(
                "Expense Type",
                options=["travel", "meal", "accommodation", "office_supplies", "other"],
            )

            # Invoice No. + Vendor side-by-side
            col_inv_no, col_vendor = st.columns([1, 1])
            with col_inv_no:
                receipt_number = st.text_input(
                    "Invoice / Receipt No. *",
                    help="Enter as shown on invoice (e.g. 180, not #180)",
                )
            with col_vendor:
                vendor = st.text_input("Vendor *")

            date_str = st.text_input("Invoice Date (DD/MM/YYYY) *")

            st.divider()

            # Amount excl. VAT + VAT 7% side-by-side
            col_excl, col_vat = st.columns([1, 1])
            with col_excl:
                excl_vat = st.number_input(
                    "Amount excl. VAT (THB) *",
                    min_value=0.0,
                    step=0.01,
                    format="%.2f",
                )
            with col_vat:
                vat_7pct = st.number_input(
                    "VAT 7% (THB) *",
                    min_value=0.0,
                    step=0.01,
                    format="%.2f",
                )

            submitted = st.form_submit_button("Submit for Review")

        # Total incl. VAT: auto-calculated read-only display (outside form so it
        # updates live, but the value used in pipeline.run() is always excl+vat)
        incl_vat = excl_vat + vat_7pct
        st.markdown('<div class="total-label">Total incl. VAT (THB)</div>', unsafe_allow_html=True)
        st.markdown(
            f'<div class="total-box">฿ {incl_vat:,.2f}</div>',
            unsafe_allow_html=True,
        )

        if submitted:
            # UI validation — block before OCR call
            errors = []
            if uploaded_file is None:
                errors.append("Please upload an invoice file.")
            if not receipt_number.strip():
                errors.append("Invoice / Receipt Number is required.")
            if not vendor.strip():
                errors.append("Vendor is required.")
            if not date_str.strip():
                errors.append("Invoice Date is required.")

            if errors:
                for err in errors:
                    st.error(err)
            else:
                with st.spinner("Processing..."):
                    try:
                        entry = pipeline.run(
                            uploaded_file=uploaded_file,
                            employee_name=employee_name,
                            expense_type=expense_type,
                            claimed_receipt_number=receipt_number,
                            claimed_vendor=vendor,
                            claimed_date=date_str,
                            claimed_excl_vat=excl_vat,
                            claimed_vat_7pct=vat_7pct,
                            claimed_incl_vat=excl_vat + vat_7pct,
                        )
                    except Exception as exc:
                        st.error(f"Submission failed: {exc}")
                        return

                sub = entry.submission
                st.divider()
                st.subheader("Submission Result")

                # Field-by-field color-coded results
                field_labels = {
                    "receipt_number": ("Invoice Number", sub.claimed_receipt_number, sub.ocr_receipt_number, sub.match_receipt_number),
                    "vendor": ("Vendor", sub.claimed_vendor, sub.ocr_vendor, sub.match_vendor),
                    "date": ("Date", sub.claimed_date, sub.ocr_date, sub.match_date),
                    "excl_vat": ("Amount excl. VAT", sub.claimed_excl_vat, sub.ocr_excl_vat, sub.match_excl_vat),
                    "vat_7pct": ("VAT 7%", sub.claimed_vat_7pct, sub.ocr_vat_7pct, sub.match_vat_7pct),
                    "incl_vat": ("Total incl. VAT", sub.claimed_incl_vat, sub.ocr_incl_vat, sub.match_incl_vat),
                }

                for _key, (label, claimed_val, ocr_val, matched) in field_labels.items():
                    msg = f"**{label}** — Claimed: `{claimed_val}` | OCR: `{ocr_val}`"
                    if matched is True:
                        st.success(msg)
                    elif matched is False:
                        st.error(msg)
                    else:
                        st.warning(f"{msg} _(OCR could not extract this field)_")

                # Rules and status
                rules_text = sub.rules_triggered if sub.rules_triggered else "none"
                st.info(f"**Rules triggered:** {rules_text}")

                status_map = {
                    "pending_approval": ("✅ Clean match — pending approver confirmation", "success"),
                    "pending_review": ("⚠️ Flagged for review", "warning"),
                    "rejected": ("❌ Rejected — see rules above", "error"),
                }
                status_val = sub.status.value
                label_text, kind = status_map.get(status_val, (status_val, "info"))
                getattr(st, kind)(f"**Status:** {label_text}")


def _render_approver_view(pipeline: ExpensePipeline) -> None:
    """
    Render the approver queue and decision interface.

    EN:
        Calls pipeline's csv_exporter.get_pending_submissions() to load queue.
        Shows message if queue is empty.
        For each AuditEntry:
          - Expandable section with submission_id and employee name as title
          - Inside: invoice image (from temp/uploads/), claimed vs OCR values table,
            mismatch detail, rules triggered
          - Approve / Reject buttons with mandatory comment text input
          - On action: calls pipeline.record_decision(...)
          - After action: reruns page to refresh queue (st.rerun())

    TH:
        เรียก pipeline's csv_exporter.get_pending_submissions() เพื่อโหลด queue
        แสดงข้อความหาก queue ว่าง
        สำหรับแต่ละ AuditEntry:
          - ส่วนที่ expandable พร้อม submission_id และชื่อพนักงานเป็น title
          - ภายใน: รูปภาพใบแจ้งหนี้ (จาก temp/uploads/), ตาราง claimed vs OCR values,
            รายละเอียด mismatch, กฎที่ triggered
          - ปุ่ม Approve / Reject พร้อม mandatory comment text input
          - เมื่อ action: เรียก pipeline.record_decision(...)
          - หลัง action: รีรัน page เพื่อ refresh queue (st.rerun())

    Args:
        pipeline (ExpensePipeline): Shared pipeline instance from main().
    """
    from src.utils.file_handler import get_upload_path

    st.title("Approver Queue")

    pending = pipeline.csv_exporter.get_pending_submissions()

    if not pending:
        st.info("No pending submissions.")
        return

    st.write(f"**{len(pending)} submission(s) awaiting review.**")

    for entry in pending:
        sub = entry.submission
        expander_label = (
            f"[{sub.status.value.upper()}] {sub.submission_id[:8]}… — "
            f"{sub.employee_name or 'Unknown'} — {sub.expense_type} — {sub.timestamp}"
        )

        with st.expander(expander_label, expanded=False):
            col_inv, col_detail = st.columns([1, 1])

            with col_inv:
                st.subheader("Invoice")
                img_path = get_upload_path(sub.submission_id, sub.invoice_filename)
                if img_path.exists():
                    if sub.invoice_filename.lower().endswith(".pdf"):
                        st.info(f"PDF file: {sub.invoice_filename}")
                    else:
                        st.image(str(img_path), use_column_width=True)
                else:
                    st.warning("Invoice image no longer available.")

            with col_detail:
                st.subheader("Claimed vs OCR")
                field_rows = [
                    ("Invoice Number", sub.claimed_receipt_number, sub.ocr_receipt_number, sub.match_receipt_number),
                    ("Vendor", sub.claimed_vendor, sub.ocr_vendor, sub.match_vendor),
                    ("Date", sub.claimed_date, sub.ocr_date, sub.match_date),
                    ("Amount excl. VAT", sub.claimed_excl_vat, sub.ocr_excl_vat, sub.match_excl_vat),
                    ("VAT 7%", sub.claimed_vat_7pct, sub.ocr_vat_7pct, sub.match_vat_7pct),
                    ("Total incl. VAT", sub.claimed_incl_vat, sub.ocr_incl_vat, sub.match_incl_vat),
                ]
                for label, claimed_val, ocr_val, matched in field_rows:
                    msg = f"**{label}** — Claimed: `{claimed_val}` | OCR: `{ocr_val}`"
                    if matched is True:
                        st.success(msg)
                    elif matched is False:
                        st.error(msg)
                    else:
                        st.warning(msg)

                rules_text = sub.rules_triggered if sub.rules_triggered else "none"
                st.info(f"**Rules triggered:** {rules_text}")

            st.divider()

            # Decision form — unique key per submission_id
            comment_key = f"comment_{sub.submission_id}"
            approve_key = f"approve_{sub.submission_id}"
            reject_key = f"reject_{sub.submission_id}"

            comment = st.text_area(
                "Approver Comment (mandatory)",
                key=comment_key,
                placeholder="Enter your comment before approving or rejecting.",
            )
            btn_col1, btn_col2 = st.columns(2)

            with btn_col1:
                if st.button("✅ Approve", key=approve_key):
                    if not comment.strip():
                        st.error("Comment is required before approving.")
                    else:
                        pipeline.record_decision(
                            submission_id=sub.submission_id,
                            action=DecisionAction.APPROVE,
                            comment=comment.strip(),
                        )
                        st.success("Approved.")
                        st.rerun()

            with btn_col2:
                if st.button("❌ Reject", key=reject_key):
                    if not comment.strip():
                        st.error("Comment is required before rejecting.")
                    else:
                        pipeline.record_decision(
                            submission_id=sub.submission_id,
                            action=DecisionAction.REJECT,
                            comment=comment.strip(),
                        )
                        st.error("Rejected.")
                        st.rerun()


def _render_batch_import_view(pipeline: ExpensePipeline) -> None:
    """
    Render the batch Excel import view.

    EN:
        Four-step flow:
          A. Download Excel template with column headers and one example row.
          B. Upload filled Excel; parse rows and assign REF001, REF002... ref codes.
          C. Upload invoice images; match each image to a ref code by filename stem.
          D. Submit all rows via pipeline.run(); show per-row results table.

    TH:
        สี่ขั้นตอน:
          A. ดาวน์โหลด Excel template พร้อม header และแถวตัวอย่าง
          B. อัปโหลด Excel ที่กรอกแล้ว; parse แถวและกำหนด ref code REF001, REF002...
          C. อัปโหลดรูปภาพใบแจ้งหนี้; จับคู่แต่ละรูปกับ ref code จาก filename stem
          D. Submit ทุกแถวผ่าน pipeline.run(); แสดงตาราง result ต่อแถว

    Args:
        pipeline (ExpensePipeline): Shared pipeline instance from main().
    """
    st.title("Batch Import")

    # ── STEP A — Download Template ────────────────────────────────────────────
    st.subheader("Step A — Download Excel Template")

    template_cols = [
        "employee_name",
        "expense_type",
        "claimed_receipt_number",
        "claimed_vendor",
        "claimed_date",
        "claimed_excl_vat",
        "claimed_vat_7pct",
        "claimed_incl_vat",
    ]
    valid_expense_types = ["travel", "meal", "accommodation", "office_supplies", "other"]

    def _build_template_bytes() -> bytes:
        """Build the Excel template in memory and return as bytes."""
        wb = openpyxl.Workbook()

        # Instructions sheet (first sheet)
        ws_info = wb.active
        ws_info.title = "Instructions"
        ws_info["A1"] = (
            "Name your invoice image files REF001.jpg, REF002.jpg ... "
            "matching the row order in the 'Data' sheet (1-indexed, zero-padded to 3 digits)."
        )
        ws_info["A2"] = f"Valid expense_type values: {', '.join(valid_expense_types)}"
        ws_info["A3"] = "claimed_date format: DD/MM/YYYY"
        ws_info["A4"] = "employee_name is optional — may be left blank."
        ws_info.column_dimensions["A"].width = 90

        # Data sheet
        ws_data = wb.create_sheet(title="Data")
        ws_data.append(template_cols)

        # Style header row bold
        bold_font = openpyxl.styles.Font(bold=True)
        for cell in ws_data[1]:
            cell.font = bold_font

        # Example row with grey fill so user knows format
        grey_fill = openpyxl.styles.PatternFill(
            fill_type="solid", fgColor="D9D9D9"
        )
        example_row = [
            "John Doe",           # employee_name
            "travel",             # expense_type
            "INV-001",            # claimed_receipt_number
            "Example Vendor Co.", # claimed_vendor
            "01/05/2026",         # claimed_date (DD/MM/YYYY)
            1000.00,              # claimed_excl_vat
            70.00,                # claimed_vat_7pct
            1070.00,              # claimed_incl_vat
        ]
        ws_data.append(example_row)
        for cell in ws_data[2]:
            cell.fill = grey_fill

        # Set column widths for readability
        col_widths = [20, 18, 25, 25, 18, 18, 18, 18]
        for i, width in enumerate(col_widths, start=1):
            ws_data.column_dimensions[
                openpyxl.utils.get_column_letter(i)
            ].width = width

        buf = io.BytesIO()
        wb.save(buf)
        return buf.getvalue()

    st.download_button(
        label="Download Excel Template",
        data=_build_template_bytes(),
        file_name="batch_import_template.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    st.caption(
        "Fill in the 'Data' sheet. Delete the grey example row before uploading. "
        "Name each invoice image file REF001.jpg, REF002.jpg ... matching row order."
    )

    st.divider()

    # ── STEP B — Upload Excel ─────────────────────────────────────────────────
    st.subheader("Step B — Upload Filled Excel")

    excel_file = st.file_uploader(
        "Upload completed Excel file (.xlsx)",
        type=["xlsx"],
        key="batch_excel_uploader",
    )

    df_rows: pd.DataFrame | None = None  # parsed rows with ref codes

    if excel_file is not None:
        try:
            df_raw = pd.read_excel(
                excel_file, sheet_name="Data", engine="openpyxl", dtype=str
            )
            # Drop fully empty rows
            df_raw = df_raw.dropna(how="all").reset_index(drop=True)

            if df_raw.empty:
                st.error("The 'Data' sheet contains no rows (or only the example row was present).")
            else:
                # Validate required columns
                missing_cols = [c for c in template_cols if c not in df_raw.columns]
                if missing_cols:
                    st.error(f"Missing columns in uploaded file: {missing_cols}")
                else:
                    # Assign REF codes based on 1-indexed row order
                    df_rows = df_raw[template_cols].copy()
                    df_rows.insert(
                        0,
                        "ref_code",
                        [f"REF{i:03d}" for i in range(1, len(df_rows) + 1)],
                    )
                    st.success(f"Parsed {len(df_rows)} row(s).")
                    st.dataframe(df_rows, use_container_width=True)
        except Exception as exc:
            st.error(f"Failed to parse Excel file: {exc}")

    if df_rows is None:
        st.stop()

    st.divider()

    # ── STEP C — Upload Invoice Images ────────────────────────────────────────
    st.subheader("Step C — Upload Invoice Images")
    st.caption(
        "Upload one image per row. File name must match the REF code "
        "(e.g. REF001.jpg, ref002.PNG). Accepted: jpg, jpeg, png, webp, pdf."
    )

    image_files = st.file_uploader(
        "Upload invoice images",
        type=["jpg", "jpeg", "png", "webp", "pdf"],
        accept_multiple_files=True,
        key="batch_image_uploader",
    )

    # Build map: ref_code (upper) → uploaded file object
    image_map: dict[str, object] = {}
    for f in image_files:
        stem = Path(f.name).stem.upper()  # e.g. "REF001"
        image_map[stem] = f

    # Completeness check table
    check_data = []
    all_matched = True
    for _, row in df_rows.iterrows():
        ref = row["ref_code"]
        summary = (
            f"{row.get('claimed_vendor', '')} | "
            f"{row.get('claimed_receipt_number', '')} | "
            f"{row.get('claimed_date', '')} | "
            f"฿{row.get('claimed_incl_vat', '')}"
        )
        has_image = ref in image_map
        if not has_image:
            all_matched = False
        check_data.append({
            "Ref": ref,
            "Row Summary": summary,
            "Image": "✅" if has_image else "❌ missing",
        })

    st.dataframe(pd.DataFrame(check_data), use_container_width=True)

    if not all_matched:
        st.warning("Some ref codes are missing their invoice image. Upload all images before submitting.")
        st.stop()

    st.divider()

    # ── STEP D — Submit All ───────────────────────────────────────────────────
    st.subheader("Step D — Submit All")

    def _to_float(val: object) -> float:
        """Convert a cell value to float; return 0.0 on blank or invalid input."""
        try:
            return float(str(val).strip())
        except (ValueError, TypeError):
            return 0.0

    if st.button("Submit All", type="primary"):
        results = []
        progress = st.progress(0, text="Submitting...")
        total = len(df_rows)

        for idx, (_, row) in enumerate(df_rows.iterrows()):
            ref = row["ref_code"]
            uploaded_img = image_map[ref]

            try:
                entry = pipeline.run(
                    uploaded_file=uploaded_img,
                    employee_name=str(row.get("employee_name", "") or ""),
                    expense_type=str(row.get("expense_type", "other")).strip(),
                    claimed_receipt_number=str(row.get("claimed_receipt_number", "")).strip(),
                    claimed_vendor=str(row.get("claimed_vendor", "")).strip(),
                    claimed_date=str(row.get("claimed_date", "")).strip(),
                    claimed_excl_vat=_to_float(row.get("claimed_excl_vat", 0)),
                    claimed_vat_7pct=_to_float(row.get("claimed_vat_7pct", 0)),
                    claimed_incl_vat=_to_float(row.get("claimed_incl_vat", 0)),
                )
                sub = entry.submission
                results.append({
                    "Ref": ref,
                    "Invoice No.": sub.claimed_receipt_number,
                    "Vendor": sub.claimed_vendor,
                    "Status": sub.status.value,
                    "Rules": sub.rules_triggered or "none",
                    "Error": "",
                })
            except Exception as exc:
                results.append({
                    "Ref": ref,
                    "Invoice No.": str(row.get("claimed_receipt_number", "")),
                    "Vendor": str(row.get("claimed_vendor", "")),
                    "Status": "error",
                    "Rules": "",
                    "Error": str(exc),
                })

            progress.progress((idx + 1) / total, text=f"Submitted {idx + 1}/{total}")

        progress.empty()
        st.success(f"Batch complete — {total} row(s) processed.")

        results_df = pd.DataFrame(results)

        # Colour-code status column via background styling
        def _style_status(val: str) -> str:
            colour_map = {
                "pending_approval": "background-color: #d4edda",
                "pending_review": "background-color: #fff3cd",
                "rejected": "background-color: #f8d7da",
                "error": "background-color: #f8d7da",
            }
            return colour_map.get(val, "")

        styled = results_df.style.map(_style_status, subset=["Status"])
        st.dataframe(styled, use_container_width=True)


def _render_report_view() -> None:
    st.title("Transaction Report")

    sub_path = Path("data/submissions.csv")
    dec_path = Path("data/decisions.csv")

    if not sub_path.exists():
        st.info("No submissions yet.")
        return

    subs = pd.read_csv(sub_path, dtype=str)

    if dec_path.exists():
        decs = pd.read_csv(dec_path, dtype=str)[
            ["submission_id", "timestamp", "action", "comment"]
        ].rename(columns={"timestamp": "decision_timestamp"})
        df = subs.merge(decs, on="submission_id", how="left")
    else:
        df = subs.copy()
        df["action"] = None
        df["comment"] = None
        df["decision_timestamp"] = None

    report = df[[
        "timestamp", "employee_name", "expense_type",
        "claimed_receipt_number", "claimed_vendor",
        "claimed_date", "claimed_incl_vat",
        "rules_triggered", "status",
        "action", "comment", "decision_timestamp",
    ]].rename(columns={
        "timestamp": "Submitted",
        "employee_name": "Employee",
        "expense_type": "Type",
        "claimed_receipt_number": "Invoice No.",
        "claimed_vendor": "Vendor",
        "claimed_date": "Date",
        "claimed_incl_vat": "Amount (THB)",
        "rules_triggered": "Flags",
        "status": "Status",
        "action": "Decision",
        "comment": "Reason",
        "decision_timestamp": "Decided At",
    })

    st.write(f"**{len(report)} transaction(s)**")
    st.dataframe(report, use_container_width=True)

    csv_bytes = report.to_csv(index=False).encode("utf-8-sig")
    st.download_button(
        label="Download CSV",
        data=csv_bytes,
        file_name="expense_report.csv",
        mime="text/csv",
    )


if __name__ == "__main__":
    main()
