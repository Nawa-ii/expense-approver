"""
src/utils/file_handler.py
=========================
Uploaded invoice file persistence utilities.

EN:
    Handles saving Streamlit UploadedFile objects to the local temp/uploads/ directory
    and cleaning them up after approver action.

    Files are named: <submission_id>_<original_filename>
    This naming allows the approver view to retrieve the correct image
    by submission_id without a lookup table.

    UPLOAD_DIR is created automatically if it does not exist.

TH:
    จัดการการบันทึก Streamlit UploadedFile objects ไปยัง directory temp/uploads/ ในเครื่อง
    และทำความสะอาดหลังจาก approver ดำเนินการ

    ไฟล์ถูกตั้งชื่อว่า: <submission_id>_<original_filename>
    การตั้งชื่อนี้ช่วยให้ approver view ดึงรูปภาพที่ถูกต้องได้
    โดย submission_id โดยไม่ต้องใช้ lookup table

    UPLOAD_DIR ถูกสร้างโดยอัตโนมัติหากไม่มี
"""

from __future__ import annotations

from pathlib import Path
from typing import Any


UPLOAD_DIR: Path = Path("temp/uploads")


def save_uploaded_file(uploaded_file: Any, submission_id: str) -> Path:
    """
    Save a Streamlit UploadedFile to temp/uploads/ and return its path.

    EN:
        Creates UPLOAD_DIR if it does not exist.
        Writes the file as: UPLOAD_DIR/<submission_id>_<uploaded_file.name>
        Reads bytes from uploaded_file.read() — compatible with Streamlit UploadedFile.
        Returns the absolute Path to the saved file.
        Does not validate file content — extension check is performed by OcrRouter.

    TH:
        สร้าง UPLOAD_DIR หากไม่มี
        เขียนไฟล์เป็น: UPLOAD_DIR/<submission_id>_<uploaded_file.name>
        อ่าน bytes จาก uploaded_file.read() — ใช้ได้กับ Streamlit UploadedFile
        คืน Path สัมบูรณ์ไปยังไฟล์ที่บันทึก
        ไม่ตรวจสอบเนื้อหาไฟล์ — การตรวจสอบ extension ทำโดย OcrRouter

    Args:
        uploaded_file (Any): Streamlit UploadedFile object.
                             Must have .name (str) and .read() -> bytes attributes.
        submission_id (str): UUID4 string used to prefix the filename.

    Returns:
        Path: Absolute path to the saved file on disk.
    """
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    dest = UPLOAD_DIR / f"{submission_id}_{uploaded_file.name}"
    dest.write_bytes(uploaded_file.read())
    return dest.resolve()


def cleanup_upload(file_path: Path) -> None:
    """
    Delete an uploaded invoice file from temp/uploads/.

    EN:
        Deletes the file at file_path if it exists.
        Silent on FileNotFoundError — idempotent.
        Called by ExpensePipeline.record_decision() after approver action,
        NOT by ExpensePipeline.run() — approver needs the file for display.

    TH:
        ลบไฟล์ที่ file_path หากมี
        ไม่แสดง error สำหรับ FileNotFoundError — idempotent
        เรียกโดย ExpensePipeline.record_decision() หลัง approver action
        ไม่ใช่โดย ExpensePipeline.run() — approver ต้องการไฟล์สำหรับแสดงผล

    Args:
        file_path (Path): Path to the uploaded file to delete.

    Returns:
        None
    """
    try:
        file_path.unlink()
    except FileNotFoundError:
        pass


def get_upload_path(submission_id: str, original_filename: str) -> Path:
    """
    Reconstruct the expected upload path for a given submission.

    EN:
        Does NOT check if the file exists — call Path.exists() if needed.
        Used by the approver view to locate the invoice image for display.

    TH:
        ไม่ตรวจสอบว่าไฟล์มีอยู่ — เรียก Path.exists() หากต้องการ
        ใช้โดย approver view เพื่อค้นหารูปภาพใบแจ้งหนี้สำหรับแสดงผล

    Args:
        submission_id (str): UUID4 string from the submission.
        original_filename (str): Original uploaded filename (basename only).

    Returns:
        Path: Expected path to the uploaded file.
    """
    return UPLOAD_DIR / f"{submission_id}_{original_filename}"
