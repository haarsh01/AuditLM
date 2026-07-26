"""JSONL dataset loader and validator.

Treats every input file as untrusted (task §9): bounded file size and per-line length, no
``eval``/``exec``/``pickle``/dynamic import (parsing goes through ``orjson.loads`` only), and path
handling that rejects traversal outside the working directory and non-regular files. Per-line
errors are collected with line numbers instead of raising on the first bad line.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import orjson
from pydantic import ValidationError

from auditlm_core.schemas.entities import TestCase

DEFAULT_MAX_FILE_SIZE_BYTES = 10 * 1024 * 1024
DEFAULT_MAX_LINE_LENGTH_BYTES = 256 * 1024


class DatasetLoadError(Exception):
    """Raised when a dataset file cannot be safely located, opened, or read at all."""


@dataclass(frozen=True)
class LineError:
    line_number: int
    message: str


@dataclass(frozen=True)
class ValidationReport:
    total_lines: int
    valid_count: int
    errors: tuple[LineError, ...] = field(default_factory=tuple)

    @property
    def is_valid(self) -> bool:
        return not self.errors


class DatasetValidationError(Exception):
    """Raised by :func:`load_testcases` when one or more lines fail validation."""

    def __init__(self, report: ValidationReport) -> None:
        self.report = report
        super().__init__(f"{len(report.errors)} invalid line(s) in dataset")


def _resolve_safe_path(path: str | Path) -> Path:
    """Resolve ``path``, rejecting traversal outside the working directory and non-regular files."""
    raw = Path(path)

    if ".." in raw.parts:
        cwd = Path.cwd().resolve()
        candidate = raw.resolve() if raw.is_absolute() else (cwd / raw).resolve()
        try:
            candidate.relative_to(cwd)
        except ValueError as exc:
            raise DatasetLoadError(
                f"Rejected path traversal outside the working directory: {path}"
            ) from exc
        resolved = candidate
    else:
        resolved = raw.resolve()

    if not resolved.exists():
        raise DatasetLoadError(f"Dataset file not found: {path}")
    if not resolved.is_file():
        raise DatasetLoadError(f"Not a regular file: {path}")
    return resolved


def _check_file_size(resolved: Path, max_file_size_bytes: int) -> None:
    size = resolved.stat().st_size
    if size > max_file_size_bytes:
        raise DatasetLoadError(
            f"Dataset file exceeds maximum size of {max_file_size_bytes} bytes: {size}"
        )


def _parse_lines(
    resolved: Path, max_line_length_bytes: int
) -> tuple[list[TestCase], list[LineError], int]:
    cases: list[TestCase] = []
    errors: list[LineError] = []
    total_lines = 0

    with resolved.open("rb") as fh:
        for line_number, raw_line in enumerate(fh, start=1):
            total_lines = line_number
            stripped = raw_line.strip(b"\n\r")
            if not stripped:
                continue

            if len(stripped) > max_line_length_bytes:
                errors.append(
                    LineError(
                        line_number,
                        f"Line exceeds maximum length of {max_line_length_bytes} bytes",
                    )
                )
                continue

            try:
                payload = orjson.loads(stripped)
            except orjson.JSONDecodeError as exc:
                errors.append(LineError(line_number, f"Invalid JSON: {exc}"))
                continue

            try:
                cases.append(TestCase.model_validate(payload))
            except ValidationError as exc:
                first_error = exc.errors()[0] if exc.errors() else None
                message = first_error["msg"] if first_error else str(exc)
                errors.append(LineError(line_number, f"Schema validation failed: {message}"))

    return cases, errors, total_lines


def validate_file(
    path: str | Path,
    *,
    max_file_size_bytes: int = DEFAULT_MAX_FILE_SIZE_BYTES,
    max_line_length_bytes: int = DEFAULT_MAX_LINE_LENGTH_BYTES,
) -> ValidationReport:
    """Validate a JSONL file of ``TestCase`` records without raising on individual bad lines."""
    resolved = _resolve_safe_path(path)
    _check_file_size(resolved, max_file_size_bytes)
    cases, errors, total_lines = _parse_lines(resolved, max_line_length_bytes)
    return ValidationReport(total_lines=total_lines, valid_count=len(cases), errors=tuple(errors))


def load_testcases(
    path: str | Path,
    *,
    max_file_size_bytes: int = DEFAULT_MAX_FILE_SIZE_BYTES,
    max_line_length_bytes: int = DEFAULT_MAX_LINE_LENGTH_BYTES,
) -> list[TestCase]:
    """Load a JSONL file, raising :class:`DatasetValidationError` if any line is invalid."""
    resolved = _resolve_safe_path(path)
    _check_file_size(resolved, max_file_size_bytes)
    cases, errors, total_lines = _parse_lines(resolved, max_line_length_bytes)
    if errors:
        raise DatasetValidationError(
            ValidationReport(total_lines=total_lines, valid_count=len(cases), errors=tuple(errors))
        )
    return cases
