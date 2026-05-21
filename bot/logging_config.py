"""Central logging setup with rotating file output and structured formatting."""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

from bot.context import get_request_id

LOG_FORMAT = "%(asctime)s | %(levelname)s | %(name)s | req=%(request_id)s | %(message)s"
DATE_FORMAT = "%Y-%m-%d %H:%M:%S"


class _RequestIdFormatter(logging.Formatter):
    """Formatter that injects a per-invocation request id for log correlation."""

    def format(self, record: logging.LogRecord) -> str:
        record.request_id = get_request_id() or "-"
        return super().format(record)


def setup_logging(log_file: Path, *, max_bytes: int = 1_048_576, backup_count: int = 5) -> None:
    """
    Configure root logging with rotating file output and request correlation ids.

    Args:
        log_file: Absolute or relative path to the primary log file.
        max_bytes: Maximum size of an individual log file before rotation occurs.
        backup_count: Number of historical rotated files to retain.

    Notes:
        This function is idempotent enough for CLI reuse: handlers are replaced when called twice.
        File logging captures detailed INFO records while the CLI owns human-readable terminal output.
    """

    log_file.parent.mkdir(parents=True, exist_ok=True)

    root_logger = logging.getLogger()
    root_logger.setLevel(logging.INFO)

    # Avoid duplicate handlers when CLI imports modules multiple times.
    for handler in list(root_logger.handlers):
        root_logger.removeHandler(handler)

    formatter = _RequestIdFormatter(fmt=LOG_FORMAT, datefmt=DATE_FORMAT)

    file_handler = RotatingFileHandler(
        filename=log_file,
        maxBytes=max_bytes,
        backupCount=backup_count,
        encoding="utf-8",
    )
    file_handler.setLevel(logging.INFO)
    file_handler.setFormatter(formatter)

    root_logger.addHandler(file_handler)


def get_logger(name: str) -> logging.Logger:
    """
    Retrieve a module-scoped logger that participates in shared formatting.

    Args:
        name: Logger name, typically ``__name__`` of the caller.

    Returns:
        Configured Logger instance.
    """

    return logging.getLogger(name)
