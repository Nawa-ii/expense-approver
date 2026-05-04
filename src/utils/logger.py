"""
src/utils/logger.py
====================
Centralized logging configuration for the Invoice Reader system.

EN:
    Provides a single get_logger() function that returns a consistently
    configured logger. All modules must import their logger from here.

    The logger name is "invoice_reader".
    Console handler: level=WARNING (user-facing warnings and errors only).
    File handler: level=INFO (full audit trail in error.log).
    File handler is attached by log_writer.setup_file_handler(), which is
    called once during application startup in main.py or app.py.

TH:
    ให้ฟังก์ชัน get_logger() เดียวที่คืน logger ที่กำหนดค่าสม่ำเสมอ
    ทุก module ต้อง import logger จากที่นี่

    ชื่อ logger คือ "invoice_reader"
    Console handler: level=WARNING (คำเตือนและข้อผิดพลาดสำหรับผู้ใช้เท่านั้น)
    File handler: level=INFO (audit trail ทั้งหมดใน error.log)
    File handler ถูกแนบโดย log_writer.setup_file_handler() ซึ่งถูกเรียก
    ครั้งเดียวระหว่าง application startup ใน main.py หรือ app.py
"""

from __future__ import annotations

import logging


LOGGER_NAME: str = "invoice_reader"


def get_logger() -> logging.Logger:
    """
    Return the application-wide logger instance.

    EN:
        Returns logging.getLogger(LOGGER_NAME).
        Does NOT configure handlers — that is done at startup.
        Safe to call multiple times; always returns the same logger instance.

    TH:
        คืนค่า logging.getLogger(LOGGER_NAME)
        ไม่กำหนดค่า handlers — ทำที่ startup
        ปลอดภัยในการเรียกหลายครั้ง; คืน logger instance เดิมเสมอ

    Returns:
        logging.Logger: The shared application logger.
    """
    logger = logging.getLogger(LOGGER_NAME)
    # Set logger level to DEBUG so handlers control what gets captured
    if not logger.handlers:
        logger.setLevel(logging.DEBUG)
        # Console handler: WARNING and above for user-facing output
        console_handler = logging.StreamHandler()
        console_handler.setLevel(logging.WARNING)
        console_formatter = logging.Formatter(
            "[%(asctime)s] [%(levelname)s] %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
        console_handler.setFormatter(console_formatter)
        logger.addHandler(console_handler)
    return logger
