#!/usr/bin/env python3
"""Validates a .diagbundle file against the DiagBundle format specification v1.0.0.

A .diagbundle is a ZIP archive containing a report.json at the root and an
optional attachments/ directory.  This script checks archive integrity,
JSON structure, required fields, enum values, timestamp formats, nesting
depth, and attachment path consistency.

Exit codes:
    0 - valid
    1 - validation failed (issues logged to stderr)
    2 - usage error
"""

import argparse
import json
import logging
import re
import sys
import zipfile
from pathlib import PurePosixPath

logger = logging.getLogger("diagbundle-validator")

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

VALID_STATUSES = {"success", "failure", "cancelled", "skipped", "unknown"}
VALID_SEVERITIES = {"debug", "info", "warning", "error", "critical"}

# ISO 8601 round-trip "O" format: 7 fractional digits + timezone offset
_ISO8601_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{7}[+-]\d{2}:\d{2}$"
)

MAX_STAGE_DEPTH = 3

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


class ValidationContext:
    """Accumulates validation issues."""

    def __init__(self) -> None:
        self.errors: list[str] = []
        self.warnings: list[str] = []

    def error(self, msg: str) -> None:
        self.errors.append(msg)
        logger.error(msg)

    def warn(self, msg: str) -> None:
        self.warnings.append(msg)
        logger.warning(msg)

    @property
    def ok(self) -> bool:
        return len(self.errors) == 0


def _check_enum(ctx: ValidationContext, value, allowed: set[str], path: str) -> None:
    if value not in allowed:
        ctx.error(f"{path}: invalid value '{value}', expected one of {sorted(allowed)}")


def _check_timestamp(ctx: ValidationContext, value, path: str) -> None:
    if not isinstance(value, str):
        ctx.error(f"{path}: expected string timestamp, got {type(value).__name__}")
        return
    if not _ISO8601_RE.match(value):
        ctx.warn(
            f"{path}: timestamp '{value}' does not match ISO 8601 round-trip 'O' format "
            "(yyyy-MM-ddTHH:mm:ss.SSSSSSSxxx)"
        )


def _check_time_order(
    ctx: ValidationContext, start, end, path: str
) -> None:
    if isinstance(start, str) and isinstance(end, str):
        if start > end:
            ctx.error(f"{path}: startTime ({start}) is after endTime ({end})")


def _check_required_string(
    ctx: ValidationContext, obj: dict, key: str, path: str
) -> str | None:
    val = obj.get(key)
    if val is None:
        ctx.error(f"{path}: missing required field '{key}'")
        return None
    if not isinstance(val, str):
        ctx.error(f"{path}.{key}: expected string, got {type(val).__name__}")
        return None
    return val


# ---------------------------------------------------------------------------
# Validation of individual model objects
# ---------------------------------------------------------------------------


def _validate_attachment(
    ctx: ValidationContext, att: dict, path: str, archive_names: set[str]
) -> None:
    if not isinstance(att, dict):
        ctx.error(f"{path}: expected object, got {type(att).__name__}")
        return

    att_path = _check_required_string(ctx, att, "path", path)
    if att_path is not None:
        # Must use forward slashes (no backslash)
        if "\\" in att_path:
            ctx.error(f"{path}.path: must use forward slashes, got '{att_path}'")

        # Must be under attachments/
        posix = PurePosixPath(att_path)
        if len(posix.parts) < 2 or posix.parts[0] != "attachments":
            ctx.error(
                f"{path}.path: must be under 'attachments/' directory, got '{att_path}'"
            )

        # Must exist in archive
        if att_path not in archive_names:
            ctx.error(
                f"{path}.path: referenced file '{att_path}' not found in archive"
            )


def _validate_attachments(
    ctx: ValidationContext, items: list, path: str, archive_names: set[str]
) -> None:
    for i, att in enumerate(items):
        _validate_attachment(ctx, att, f"{path}[{i}]", archive_names)


def _validate_log(
    ctx: ValidationContext, log: dict, path: str, archive_names: set[str]
) -> None:
    if not isinstance(log, dict):
        ctx.error(f"{path}: expected object, got {type(log).__name__}")
        return

    time = _check_required_string(ctx, log, "time", path)
    if time is not None:
        _check_timestamp(ctx, time, f"{path}.time")

    sev = log.get("severity")
    if sev is None:
        ctx.error(f"{path}: missing required field 'severity'")
    else:
        _check_enum(ctx, sev, VALID_SEVERITIES, f"{path}.severity")

    if log.get("message") is None:
        ctx.error(f"{path}: missing required field 'message'")

    if "attachments" in log and isinstance(log["attachments"], list):
        _validate_attachments(ctx, log["attachments"], f"{path}.attachments", archive_names)


def _validate_logs(
    ctx: ValidationContext, items: list, path: str, archive_names: set[str]
) -> None:
    for i, log in enumerate(items):
        _validate_log(ctx, log, f"{path}[{i}]", archive_names)


def _validate_progress(ctx: ValidationContext, prog: dict, path: str) -> None:
    if not isinstance(prog, dict):
        ctx.error(f"{path}: expected object, got {type(prog).__name__}")
        return
    for field in ("current", "total"):
        val = prog.get(field)
        if val is None:
            ctx.error(f"{path}: missing required field '{field}'")
        elif not isinstance(val, (int, float)):
            ctx.error(f"{path}.{field}: expected number, got {type(val).__name__}")


def _validate_stage(
    ctx: ValidationContext, stage: dict, path: str, depth: int, archive_names: set[str]
) -> None:
    if not isinstance(stage, dict):
        ctx.error(f"{path}: expected object, got {type(stage).__name__}")
        return

    _check_required_string(ctx, stage, "name", path)

    status = stage.get("status")
    if status is None:
        ctx.error(f"{path}: missing required field 'status'")
    else:
        _check_enum(ctx, status, VALID_STATUSES, f"{path}.status")

    if "severity" in stage:
        _check_enum(ctx, stage["severity"], VALID_SEVERITIES, f"{path}.severity")

    start = _check_required_string(ctx, stage, "startTime", path)
    end = _check_required_string(ctx, stage, "endTime", path)
    if start:
        _check_timestamp(ctx, start, f"{path}.startTime")
    if end:
        _check_timestamp(ctx, end, f"{path}.endTime")
    if start and end:
        _check_time_order(ctx, start, end, path)

    if "progress" in stage:
        _validate_progress(ctx, stage["progress"], f"{path}.progress")

    if "logs" in stage and isinstance(stage["logs"], list):
        _validate_logs(ctx, stage["logs"], f"{path}.logs", archive_names)

    if "attachments" in stage and isinstance(stage["attachments"], list):
        _validate_attachments(
            ctx, stage["attachments"], f"{path}.attachments", archive_names
        )

    # Children (steps)
    if "steps" in stage:
        if depth >= MAX_STAGE_DEPTH:
            ctx.error(
                f"{path}.steps: nesting exceeds maximum depth of {MAX_STAGE_DEPTH} "
                f"(stage at depth {depth} must not contain steps)"
            )
        elif isinstance(stage["steps"], list):
            for i, child in enumerate(stage["steps"]):
                _validate_stage(
                    ctx, child, f"{path}.steps[{i}]", depth + 1, archive_names
                )


def _validate_environment(ctx: ValidationContext, env: dict, path: str) -> None:
    if not isinstance(env, dict):
        ctx.error(f"{path}: expected object, got {type(env).__name__}")
        return
    # All fields are optional; just check that custom is a dict if present
    if "custom" in env and not isinstance(env["custom"], dict):
        ctx.error(f"{path}.custom: expected object, got {type(env['custom']).__name__}")


def _validate_report(
    ctx: ValidationContext, report: dict, archive_names: set[str]
) -> None:
    if not isinstance(report, dict):
        ctx.error("report.json: root must be a JSON object")
        return

    path = "report"

    # formatVersion
    fv = _check_required_string(ctx, report, "formatVersion", path)
    if fv is not None and fv != "1.0.0":
        ctx.error(f"{path}.formatVersion: expected '1.0.0', got '{fv}'")

    # id
    _check_required_string(ctx, report, "id", path)

    # name
    _check_required_string(ctx, report, "name", path)

    # status
    status = report.get("status")
    if status is None:
        ctx.error(f"{path}: missing required field 'status'")
    else:
        _check_enum(ctx, status, VALID_STATUSES, f"{path}.status")

    # severity
    sev = report.get("severity")
    if sev is None:
        ctx.error(f"{path}: missing required field 'severity'")
    else:
        _check_enum(ctx, sev, VALID_SEVERITIES, f"{path}.severity")

    # timestamps
    start = _check_required_string(ctx, report, "startTime", path)
    end = _check_required_string(ctx, report, "endTime", path)
    if start:
        _check_timestamp(ctx, start, f"{path}.startTime")
    if end:
        _check_timestamp(ctx, end, f"{path}.endTime")
    if start and end:
        _check_time_order(ctx, start, end, path)

    # environment
    if "environment" in report:
        _validate_environment(ctx, report["environment"], f"{path}.environment")

    # stages
    if "stages" in report and isinstance(report["stages"], list):
        for i, stage in enumerate(report["stages"]):
            _validate_stage(ctx, stage, f"{path}.stages[{i}]", 1, archive_names)

    # logs
    if "logs" in report and isinstance(report["logs"], list):
        _validate_logs(ctx, report["logs"], f"{path}.logs", archive_names)

    # attachments
    if "attachments" in report and isinstance(report["attachments"], list):
        _validate_attachments(
            ctx, report["attachments"], f"{path}.attachments", archive_names
        )


# ---------------------------------------------------------------------------
# Archive-level validation
# ---------------------------------------------------------------------------


def _validate_archive_entries(ctx: ValidationContext, archive_names: set[str]) -> None:
    """Check that no unexpected files exist outside report.json and attachments/."""
    for name in archive_names:
        if name == "report.json":
            continue
        posix = PurePosixPath(name)
        if posix.parts[0] != "attachments":
            ctx.warn(
                f"archive: unexpected entry '{name}' outside of 'attachments/' directory"
            )


def validate(filepath: str) -> ValidationContext:
    """Validate a .diagbundle file.

    Returns a :class:`ValidationContext` with collected errors and warnings.
    Use ``ctx.ok`` to check whether the file is valid.
    """
    ctx = ValidationContext()

    # --- ZIP integrity ---
    if not zipfile.is_zipfile(filepath):
        ctx.error(f"'{filepath}' is not a valid ZIP archive")
        logger.info("Validation finished: FAILED")
        return ctx

    try:
        zf = zipfile.ZipFile(filepath, "r")
    except zipfile.BadZipFile as exc:
        ctx.error(f"Cannot open ZIP archive: {exc}")
        logger.info("Validation finished: FAILED")
        return ctx

    with zf:
        # CRC check
        bad = zf.testzip()
        if bad is not None:
            ctx.error(f"CRC-32 checksum failed for entry '{bad}'")

        archive_names = set(zf.namelist())

        # Must contain report.json at root
        if "report.json" not in archive_names:
            ctx.error("archive: missing required 'report.json' at root")
        else:
            # Parse and validate report
            try:
                raw = zf.read("report.json")
                report = json.loads(raw)
            except json.JSONDecodeError as exc:
                ctx.error(f"report.json: invalid JSON — {exc}")
            else:
                _validate_report(ctx, report, archive_names)

        _validate_archive_entries(ctx, archive_names)

    # --- Summary ---
    if ctx.warnings:
        logger.info("Warnings: %d", len(ctx.warnings))
    if ctx.errors:
        logger.info("Errors: %d", len(ctx.errors))
        logger.info("Validation finished: FAILED")
    else:
        logger.info("Validation finished: PASSED")

    return ctx


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Validate a .diagbundle file against the format specification."
    )
    parser.add_argument("file", help="Path to the .diagbundle file to validate")
    parser.add_argument(
        "-v", "--verbose", action="store_true", help="Enable verbose output"
    )
    args = parser.parse_args()

    level = logging.DEBUG if args.verbose else logging.INFO
    logging.basicConfig(
        format="%(levelname)-8s %(message)s",
        level=level,
        stream=sys.stderr,
    )

    try:
        ctx = validate(args.file)
    except FileNotFoundError:
        logger.error("File not found: %s", args.file)
        return 2
    except PermissionError:
        logger.error("Permission denied: %s", args.file)
        return 2

    return 0 if ctx.ok else 1


if __name__ == "__main__":
    sys.exit(main())
