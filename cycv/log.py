"""Suppress noisy computer vision dependencies."""

import logging
import os


class _MinLevel(logging.Filter):
    def filter(self, record):
        return record.levelno >= logging.WARNING


def quiet_ocr():
    for key, value in {
        "FLAGS_call_stack_level": "0",
        "PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK": "True",
        "GLOG_minloglevel": "3",
        "OPENCV_LOG_LEVEL": "ERROR",
        "OPENCV_VIDEOIO_DEBUG": "0",
    }.items():
        os.environ.setdefault(key, value)
    for name in ("ppocr", "paddle", "paddlex", "paddleocr", "PIL"):
        logger = logging.getLogger(name)
        logger.setLevel(logging.ERROR)
        if not any(isinstance(item, _MinLevel) for item in logger.filters):
            logger.addFilter(_MinLevel())
