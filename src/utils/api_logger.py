"""
src/utils/api_logger.py
========================
Dedicated logger for OCR.space API call auditing.

EN:
    Writes one structured log entry per API call to logs/api_calls.log.
    This log is SEPARATE from error.log — it is an audit trail, not an
    error log.

    Log format (one line per call):
        [TIMESTAMP] filename=<name> response_time=<sec>s status=<http_code>
        cost_units=<n> exit_code=<code> error=<message or "">

    Example:
        [2026-04-28 10:15:32] filename=invoice_001.pdf response_time=1.23s
        status=200 cost_units=1 exit_code=1 error=

    This module is used ONLY by src/ocr/api_client.py.
    Do NOT import this from pipeline.py or any other module.

TH:
    เขียน log entry หนึ่งรายการต่อ API call ไปยัง logs/api_calls.log
    log นี้แยกจาก error.log — เป็น audit trail ไม่ใช่ error log

    รูปแบบ log (หนึ่งบรรทัดต่อการเรียก):
        [TIMESTAMP] filename=<name> response_time=<sec>s status=<http_code>
        cost_units=<n> exit_code=<code> error=<message หรือ "">

    โมดูลนี้ใช้โดย src/ocr/api_client.py เท่านั้น
    ห้าม import จาก pipeline.py หรือโมดูลอื่นๆ

Constants:
    API_LOG_LOGGER_NAME (str): Dedicated Python logger name
    API_LOG_DATE_FORMAT (str): Timestamp format for log entries
"""

from __future__ import annotations

import datetime
import logging
from pathlib import Path


API_LOG_LOGGER_NAME: str = "invoice_reader_api_calls"
API_LOG_DATE_FORMAT: str = "%Y-%m-%d %H:%M:%S"


class ApiLogger:
    """
    Writes structured API call log entries to logs/api_calls.log.

    EN:
        Instantiated with the path to api_calls.log.
        Each log_call() invocation writes exactly one line.
        Uses a dedicated Python logger (name=API_LOG_LOGGER_NAME)
        to avoid mixing entries into error.log.

    TH:
        สร้าง instance พร้อม path ไปยัง api_calls.log
        แต่ละการเรียก log_call() เขียนหนึ่งบรรทัดพอดี
        ใช้ Python logger เฉพาะเพื่อหลีกเลี่ยงการผสม entries เข้า error.log
    """

    def __init__(self, log_path: Path) -> None:
        """
        Initialize ApiLogger with the target log file path.

        EN:
            Creates or appends to log_path.
            Sets up a FileHandler on the dedicated logger.
            Idempotent — if a FileHandler is already attached to the dedicated
            logger, does not add a duplicate.

        TH:
            สร้างหรือต่อท้าย log_path
            ตั้งค่า FileHandler บน dedicated logger
            Idempotent — หาก FileHandler ถูกแนบแล้ว จะไม่เพิ่มซ้ำ

        Args:
            log_path (Path): Absolute path to api_calls.log.
                             Parent directory must exist.
        """
        self._logger = logging.getLogger(API_LOG_LOGGER_NAME)
        self._logger.setLevel(logging.INFO)
        self._logger.propagate = False  # Keep api_calls.log entries out of error.log

        # Idempotent: only add a FileHandler if none is attached yet
        if not any(isinstance(h, logging.FileHandler) for h in self._logger.handlers):
            handler = logging.FileHandler(str(log_path), encoding="utf-8")
            handler.setLevel(logging.INFO)
            # Use a simple format; the message itself carries all structured fields
            formatter = logging.Formatter("%(message)s")
            handler.setFormatter(formatter)
            self._logger.addHandler(handler)

    def log_call(
        self,
        filename: str,
        response_time: float,
        status_code: int,
        cost_units: int,
        exit_code: str,
        error_message: str,
    ) -> None:
        """
        Write one API call log entry.

        EN:
            Formats and writes a single log line to api_calls.log.
            Called once per API attempt from ApiClient.extract().
            All parameters are serialized to strings; no None values accepted.

            Output format:
                [YYYY-MM-DD HH:MM:SS] filename=<name> response_time=<sec>s
                status=<http_code> cost_units=<n> exit_code=<code>
                error=<error_message>

        TH:
            จัดรูปแบบและเขียน log line หนึ่งบรรทัดไปยัง api_calls.log
            ถูกเรียกหนึ่งครั้งต่อ API attempt จาก ApiClient.extract()
            พารามิเตอร์ทั้งหมดถูก serialize เป็น string ไม่มีค่า None

        Args:
            filename (str): Basename of the invoice file being processed.
            response_time (float): Round-trip time in seconds (0.0 if request failed
                                   before completion).
            status_code (int): HTTP status code (0 if request never completed).
            cost_units (int): OCR.space cost units (0 if not available).
            exit_code (str): OCR.space exit code string, or "" if not available.
            error_message (str): Error description, or "" if successful.

        Returns:
            None
        """
        timestamp = datetime.datetime.utcnow().strftime(API_LOG_DATE_FORMAT)
        line = (
            f"[{timestamp}] filename={filename} "
            f"response_time={response_time:.2f}s "
            f"status={status_code} "
            f"cost_units={cost_units} "
            f"exit_code={exit_code} "
            f"error={error_message}"
        )
        self._logger.info(line)
