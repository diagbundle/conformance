"""Generate .diagbundle test fixtures as in-memory ZIP bytes.

Each public function returns a 4-tuple:
    (data: bytes, expected_valid: bool, description: str, expected_errors: list[str] | None)

- ``expected_errors = None`` means the test only checks pass/fail (used for
  large multi-issue bundles and valid bundles).
- ``expected_errors = [...]`` means the test asserts that every substring
  appears in exactly one collected error, and that no extra errors exist.
"""

import io
import json
import zipfile


def _ts(minutes: int = 0, seconds: int = 0) -> str:
    """Return a spec-compliant ISO 8601 round-trip 'O' timestamp."""
    m = 30 + minutes
    s = seconds
    return f"2026-04-10T10:{m:02d}:{s:02d}.0000000+02:00"


def _minimal_report(**overrides) -> dict:
    """Return a minimal valid report dict."""
    base = {
        "formatVersion": "1.0.0",
        "id": "00000000-0000-0000-0000-000000000001",
        "name": "Test Report",
        "status": "success",
        "severity": "info",
        "startTime": _ts(),
        "endTime": _ts(minutes=5),
    }
    base.update(overrides)
    return base


def _make_bundle(report: dict, files: dict[str, bytes] | None = None) -> bytes:
    """Create a ZIP archive with report.json and optional extra files."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("report.json", json.dumps(report, indent=2))
        for name, data in (files or {}).items():
            zf.writestr(name, data)
    return buf.getvalue()


# =========================================================================
# VALID bundles  (expected_errors=None — just check pass/fail)
# =========================================================================


def bundle_valid_bare_minimum():
    """Bare minimum: only required fields, no stages/logs/attachments."""
    return _make_bundle(_minimal_report()), True, "valid: bare minimum report", None


def bundle_valid_all_statuses():
    """Report with stages exercising every status value."""
    stages = []
    for status in ("success", "failure", "cancelled", "skipped", "unknown"):
        stages.append({
            "name": f"Stage {status}",
            "status": status,
            "startTime": _ts(),
            "endTime": _ts(minutes=1),
        })
    report = _minimal_report(stages=stages)
    return _make_bundle(report), True, "valid: all status values", None


def bundle_valid_all_severities():
    """Logs exercising every severity value."""
    logs = []
    for sev in ("debug", "info", "warning", "error", "critical"):
        logs.append({
            "time": _ts(seconds=int(sev == "critical")),
            "severity": sev,
            "message": f"Log at {sev}",
        })
    report = _minimal_report(severity="critical", logs=logs)
    return _make_bundle(report), True, "valid: all severity values", None


def bundle_valid_full_environment():
    """Report with a complete environment block including custom fields."""
    env = {
        "appVersion": "3.2.1",
        "appBuild": "2048",
        "os": "iOS 18.4",
        "device": "iPhone 16 Pro",
        "locale": "en-US",
        "timezone": "Europe/Paris",
        "runtime": ".NET 9.0",
        "custom": {
            "featureFlags": ["dark-mode", "beta-search"],
            "memoryMB": 6144,
            "isJailbroken": False,
            "build": {"commit": "abc123", "ci": True},
        },
    }
    report = _minimal_report(environment=env)
    return _make_bundle(report), True, "valid: full environment with nested custom fields", None


def bundle_valid_attributes_everywhere():
    """Attributes on report, stages, and logs with diverse value types."""
    report = _minimal_report(
        attributes={
            "runId": 42,
            "tags": ["nightly", "regression"],
            "config": {"retries": 3, "parallel": True},
            "note": None,
        },
        stages=[{
            "name": "Attributed stage",
            "status": "success",
            "startTime": _ts(),
            "endTime": _ts(minutes=1),
            "attributes": {"attempt": 1, "cached": False},
        }],
        logs=[{
            "time": _ts(),
            "severity": "info",
            "message": "hello",
            "attributes": {"source": "unit-test"},
        }],
    )
    return _make_bundle(report), True, "valid: attributes on report, stage, and log", None


def bundle_valid_max_depth():
    """Three-level nesting: stage -> step -> action (the maximum)."""
    action = {
        "name": "Action 1.1.1",
        "status": "success",
        "startTime": _ts(),
        "endTime": _ts(minutes=1),
    }
    step = {
        "name": "Step 1.1",
        "status": "success",
        "startTime": _ts(),
        "endTime": _ts(minutes=2),
        "steps": [action],
    }
    stage = {
        "name": "Stage 1",
        "status": "success",
        "startTime": _ts(),
        "endTime": _ts(minutes=3),
        "steps": [step],
    }
    report = _minimal_report(stages=[stage])
    return _make_bundle(report), True, "valid: 3-level nesting (stage/step/action)", None


def bundle_valid_many_attachments():
    """Report with many attachments across report, stages, and logs."""
    files = {}
    report_atts = []
    for i in range(10):
        path = f"attachments/report/file_{i}.txt"
        files[path] = f"content {i}".encode()
        report_atts.append({
            "path": path,
            "type": "logs",
            "description": f"Report file {i}",
            "mediaType": "text/plain",
            "size": len(files[path]),
        })

    stage_atts = []
    for i in range(5):
        path = f"attachments/stage/screenshot_{i}.png"
        files[path] = b"\x89PNG fake"
        stage_atts.append({
            "path": path,
            "type": "screenshot",
            "mediaType": "image/png",
        })

    log_att_path = "attachments/logs/trace.json"
    files[log_att_path] = b'{"spans":[]}'

    report = _minimal_report(
        attachments=report_atts,
        stages=[{
            "name": "Visual checks",
            "status": "success",
            "startTime": _ts(),
            "endTime": _ts(minutes=2),
            "attachments": stage_atts,
            "logs": [{
                "time": _ts(minutes=1),
                "severity": "debug",
                "message": "Captured trace",
                "attachments": [{
                    "path": log_att_path,
                    "type": "logs",
                    "notes": "OpenTelemetry export",
                    "mediaType": "application/json",
                    "size": len(files[log_att_path]),
                }],
            }],
        }],
    )
    return _make_bundle(report, files), True, "valid: 16 attachments across report/stage/log", None


def bundle_valid_subdirectory_attachments():
    """Attachments organized in nested subdirectories under attachments/."""
    files = {
        "attachments/network/requests/api_call.har": b"{}",
        "attachments/network/dns.log": b"lookup ...",
        "attachments/ui/screenshots/home.png": b"\x89PNG",
        "attachments/ui/screenshots/detail.png": b"\x89PNG",
    }
    atts = [{"path": p} for p in files]
    report = _minimal_report(attachments=atts)
    return _make_bundle(report, files), True, "valid: deeply nested attachment subdirectories", None


def bundle_valid_progress():
    """Stages with progress tracking."""
    report = _minimal_report(stages=[
        {
            "name": "Download",
            "status": "success",
            "startTime": _ts(),
            "endTime": _ts(minutes=2),
            "progress": {"current": 1024, "total": 1024, "unit": "bytes"},
        },
        {
            "name": "Processing",
            "status": "failure",
            "startTime": _ts(minutes=2),
            "endTime": _ts(minutes=5),
            "progress": {"current": 37, "total": 100},
        },
    ])
    return _make_bundle(report), True, "valid: stages with progress objects", None


def bundle_valid_large_complex():
    """A large realistic bundle with many stages, logs, and attachments."""
    files = {}
    stages = []
    for s in range(5):
        steps = []
        for st in range(3):
            actions = []
            for a in range(2):
                att_path = f"attachments/s{s}/st{st}/a{a}.bin"
                files[att_path] = bytes(range(256))
                actions.append({
                    "name": f"Action {s}.{st}.{a}",
                    "status": "success",
                    "severity": "debug",
                    "startTime": _ts(minutes=s, seconds=st * 10 + a),
                    "endTime": _ts(minutes=s, seconds=st * 10 + a + 1),
                    "attachments": [{"path": att_path, "type": "3D texture", "size": 256}],
                    "logs": [{
                        "time": _ts(minutes=s, seconds=st * 10 + a),
                        "severity": "info",
                        "message": f"Running action {a}",
                    }],
                })
            steps.append({
                "name": f"Step {s}.{st}",
                "status": "success",
                "startTime": _ts(minutes=s, seconds=st * 10),
                "endTime": _ts(minutes=s, seconds=st * 10 + 5),
                "steps": actions,
                "progress": {"current": st + 1, "total": 3, "unit": "steps"},
            })
        stages.append({
            "name": f"Stage {s}",
            "status": "success",
            "severity": "info",
            "startTime": _ts(minutes=s),
            "endTime": _ts(minutes=s + 1),
            "steps": steps,
            "attributes": {"index": s, "parallel": s % 2 == 0},
        })

    report = _minimal_report(
        name="Full integration run",
        severity="info",
        stages=stages,
        environment={
            "appVersion": "5.0.0",
            "os": "macOS 15.4",
            "device": "MacBook Pro M4",
            "custom": {"cores": 12, "ram": "36GB"},
        },
        attributes={"suite": "integration", "ci": True},
    )
    return _make_bundle(report, files), True, "valid: large complex bundle (5 stages x 3 steps x 2 actions)", None


# =========================================================================
# INVALID bundles — single issue each (specific expected errors)
# =========================================================================


def bundle_invalid_not_a_zip():
    """Plain text file, not a ZIP archive."""
    return (
        b"This is not a zip file at all.",
        False,
        "invalid: not a ZIP archive",
        ["is not a valid ZIP archive"],
    )


def bundle_invalid_missing_report_json():
    """Valid ZIP but without report.json."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("attachments/data.txt", "hello")
    return (
        buf.getvalue(),
        False,
        "invalid: ZIP missing report.json",
        ["missing required 'report.json' at root"],
    )


def bundle_invalid_malformed_json():
    """report.json contains invalid JSON."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("report.json", "{not valid json!!!")
    return (
        buf.getvalue(),
        False,
        "invalid: malformed JSON in report.json",
        ["report.json: invalid JSON"],
    )


def bundle_invalid_json_array_root():
    """report.json root is an array instead of object."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("report.json", "[]")
    return (
        buf.getvalue(),
        False,
        "invalid: report.json root is array, not object",
        ["root must be a JSON object"],
    )


def bundle_invalid_wrong_format_version():
    """formatVersion is not 1.0.0."""
    report = _minimal_report(formatVersion="2.0.0")
    return (
        _make_bundle(report),
        False,
        "invalid: wrong formatVersion",
        ["formatVersion: expected '1.0.0', got '2.0.0'"],
    )


def bundle_invalid_missing_id():
    """Missing required 'id' field."""
    report = _minimal_report()
    del report["id"]
    return (
        _make_bundle(report),
        False,
        "invalid: missing id",
        ["missing required field 'id'"],
    )


def bundle_invalid_missing_name():
    """Missing required 'name' field."""
    report = _minimal_report()
    del report["name"]
    return (
        _make_bundle(report),
        False,
        "invalid: missing name",
        ["missing required field 'name'"],
    )


def bundle_invalid_missing_status():
    """Missing required 'status' field."""
    report = _minimal_report()
    del report["status"]
    return (
        _make_bundle(report),
        False,
        "invalid: missing status",
        ["missing required field 'status'"],
    )


def bundle_invalid_missing_severity():
    """Missing required 'severity' field."""
    report = _minimal_report()
    del report["severity"]
    return (
        _make_bundle(report),
        False,
        "invalid: missing severity",
        ["missing required field 'severity'"],
    )


def bundle_invalid_missing_start_time():
    """Missing required 'startTime' field."""
    report = _minimal_report()
    del report["startTime"]
    return (
        _make_bundle(report),
        False,
        "invalid: missing startTime",
        ["missing required field 'startTime'"],
    )


def bundle_invalid_missing_end_time():
    """Missing required 'endTime' field."""
    report = _minimal_report()
    del report["endTime"]
    return (
        _make_bundle(report),
        False,
        "invalid: missing endTime",
        ["missing required field 'endTime'"],
    )


def bundle_invalid_bad_status():
    """Invalid status enum value."""
    report = _minimal_report(status="completed")
    return (
        _make_bundle(report),
        False,
        "invalid: bad status value",
        ["invalid value 'completed'"],
    )


def bundle_invalid_bad_severity():
    """Invalid severity enum value."""
    report = _minimal_report(severity="fatal")
    return (
        _make_bundle(report),
        False,
        "invalid: bad severity value",
        ["invalid value 'fatal'"],
    )


def bundle_invalid_time_order():
    """startTime is after endTime."""
    report = _minimal_report(
        startTime=_ts(minutes=10),
        endTime=_ts(minutes=0),
    )
    return (
        _make_bundle(report),
        False,
        "invalid: startTime after endTime",
        ["report: startTime (2026-04-10T10:40:00.0000000+02:00) is after endTime"],
    )


def bundle_invalid_nesting_too_deep():
    """4-level nesting (exceeds max depth of 3)."""
    level4 = {
        "name": "Level 4 (illegal)",
        "status": "success",
        "startTime": _ts(),
        "endTime": _ts(minutes=1),
    }
    level3 = {
        "name": "Level 3",
        "status": "success",
        "startTime": _ts(),
        "endTime": _ts(minutes=1),
        "steps": [level4],
    }
    level2 = {
        "name": "Level 2",
        "status": "success",
        "startTime": _ts(),
        "endTime": _ts(minutes=1),
        "steps": [level3],
    }
    level1 = {
        "name": "Level 1",
        "status": "success",
        "startTime": _ts(),
        "endTime": _ts(minutes=1),
        "steps": [level2],
    }
    report = _minimal_report(stages=[level1])
    return (
        _make_bundle(report),
        False,
        "invalid: nesting depth 4 exceeds max of 3",
        ["nesting exceeds maximum depth of 3"],
    )


def bundle_invalid_attachment_missing_file():
    """Attachment path references a file not in the archive."""
    report = _minimal_report(attachments=[{"path": "attachments/ghost.txt"}])
    return (
        _make_bundle(report),
        False,
        "invalid: attachment references missing file",
        ["referenced file 'attachments/ghost.txt' not found in archive"],
    )


def bundle_invalid_attachment_backslash():
    """Attachment path uses backslashes."""
    files = {"attachments/data.txt": b"x"}
    report = _minimal_report(attachments=[{"path": "attachments\\data.txt"}])
    return (
        _make_bundle(report, files),
        False,
        "invalid: attachment path with backslash",
        [
            "must use forward slashes",
            "must be under 'attachments/' directory",
            "not found in archive",
        ],
    )


def bundle_invalid_attachment_outside_dir():
    """Attachment path not under attachments/ directory."""
    files = {"other/data.txt": b"x"}
    report = _minimal_report(attachments=[{"path": "other/data.txt"}])
    return (
        _make_bundle(report, files),
        False,
        "invalid: attachment path outside attachments/",
        ["must be under 'attachments/' directory"],
    )


def bundle_invalid_attachment_missing_path():
    """Attachment object missing required 'path' field."""
    report = _minimal_report(attachments=[{"type": "screenshot"}])
    return (
        _make_bundle(report),
        False,
        "invalid: attachment missing path field",
        ["missing required field 'path'"],
    )


def bundle_invalid_log_missing_severity():
    """Log entry missing required 'severity' field."""
    report = _minimal_report(logs=[{
        "time": _ts(),
        "message": "hello",
    }])
    return (
        _make_bundle(report),
        False,
        "invalid: log missing severity",
        ["logs[0]: missing required field 'severity'"],
    )


def bundle_invalid_log_missing_message():
    """Log entry missing required 'message' field."""
    report = _minimal_report(logs=[{
        "time": _ts(),
        "severity": "info",
    }])
    return (
        _make_bundle(report),
        False,
        "invalid: log missing message",
        ["logs[0]: missing required field 'message'"],
    )


def bundle_invalid_log_missing_time():
    """Log entry missing required 'time' field."""
    report = _minimal_report(logs=[{
        "severity": "info",
        "message": "hello",
    }])
    return (
        _make_bundle(report),
        False,
        "invalid: log missing time",
        ["logs[0]: missing required field 'time'"],
    )


def bundle_invalid_log_bad_severity():
    """Log entry with invalid severity value."""
    report = _minimal_report(logs=[{
        "time": _ts(),
        "severity": "verbose",
        "message": "hello",
    }])
    return (
        _make_bundle(report),
        False,
        "invalid: log with bad severity",
        ["logs[0].severity: invalid value 'verbose'"],
    )


def bundle_invalid_stage_missing_name():
    """Stage missing required 'name' field."""
    report = _minimal_report(stages=[{
        "status": "success",
        "startTime": _ts(),
        "endTime": _ts(minutes=1),
    }])
    return (
        _make_bundle(report),
        False,
        "invalid: stage missing name",
        ["stages[0]: missing required field 'name'"],
    )


def bundle_invalid_stage_missing_status():
    """Stage missing required 'status' field."""
    report = _minimal_report(stages=[{
        "name": "Oops",
        "startTime": _ts(),
        "endTime": _ts(minutes=1),
    }])
    return (
        _make_bundle(report),
        False,
        "invalid: stage missing status",
        ["stages[0]: missing required field 'status'"],
    )


def bundle_invalid_stage_time_order():
    """Stage startTime after endTime."""
    report = _minimal_report(stages=[{
        "name": "Backwards",
        "status": "success",
        "startTime": _ts(minutes=5),
        "endTime": _ts(minutes=0),
    }])
    return (
        _make_bundle(report),
        False,
        "invalid: stage startTime after endTime",
        ["stages[0]: startTime (2026-04-10T10:35:00.0000000+02:00) is after endTime"],
    )


def bundle_invalid_stage_bad_severity():
    """Stage with invalid severity value."""
    report = _minimal_report(stages=[{
        "name": "Bad sev",
        "status": "success",
        "severity": "panic",
        "startTime": _ts(),
        "endTime": _ts(minutes=1),
    }])
    return (
        _make_bundle(report),
        False,
        "invalid: stage with bad severity",
        ["stages[0].severity: invalid value 'panic'"],
    )


def bundle_invalid_progress_missing_total():
    """Progress object missing 'total'."""
    report = _minimal_report(stages=[{
        "name": "Prog",
        "status": "success",
        "startTime": _ts(),
        "endTime": _ts(minutes=1),
        "progress": {"current": 5},
    }])
    return (
        _make_bundle(report),
        False,
        "invalid: progress missing total",
        ["progress: missing required field 'total'"],
    )


def bundle_invalid_progress_missing_current():
    """Progress object missing 'current'."""
    report = _minimal_report(stages=[{
        "name": "Prog",
        "status": "success",
        "startTime": _ts(),
        "endTime": _ts(minutes=1),
        "progress": {"total": 10},
    }])
    return (
        _make_bundle(report),
        False,
        "invalid: progress missing current",
        ["progress: missing required field 'current'"],
    )


def bundle_invalid_progress_wrong_type():
    """Progress 'current' is a string instead of number."""
    report = _minimal_report(stages=[{
        "name": "Prog",
        "status": "success",
        "startTime": _ts(),
        "endTime": _ts(minutes=1),
        "progress": {"current": "five", "total": 10},
    }])
    return (
        _make_bundle(report),
        False,
        "invalid: progress current is string",
        ["progress.current: expected number, got str"],
    )


def bundle_invalid_environment_custom_not_object():
    """Environment 'custom' is an array instead of object."""
    report = _minimal_report(environment={"custom": ["a", "b"]})
    return (
        _make_bundle(report),
        False,
        "invalid: environment custom is array",
        ["environment.custom: expected object, got list"],
    )


# =========================================================================
# INVALID bundles — multiple issues (expected_errors=None, just pass/fail)
# =========================================================================


def bundle_invalid_many_issues():
    """Bundle with many simultaneous problems."""
    report = {
        "formatVersion": "99.0.0",
        # missing id
        "name": "Chaos",
        "status": "banana",
        "severity": "apocalyptic",
        "startTime": _ts(minutes=10),
        "endTime": _ts(minutes=0),
        "environment": {"custom": "not-an-object"},
        "stages": [
            {
                # missing name
                "status": "nope",
                "startTime": _ts(minutes=5),
                "endTime": _ts(minutes=0),
                "steps": [{
                    "name": "Deep",
                    "status": "success",
                    "startTime": _ts(),
                    "endTime": _ts(minutes=1),
                    "steps": [{
                        "name": "Deeper",
                        "status": "success",
                        "startTime": _ts(),
                        "endTime": _ts(minutes=1),
                        "steps": [{"name": "TOO DEEP", "status": "success",
                                    "startTime": _ts(), "endTime": _ts(minutes=1)}],
                    }],
                }],
                "progress": {"current": "nope"},
            },
        ],
        "logs": [
            {"severity": "lol"},
            {"time": _ts(), "message": "no severity"},
        ],
        "attachments": [
            {"path": "attachments/missing.bin"},
            {"path": "outside.txt"},
            {"path": "attachments\\backslash.txt"},
            {"type": "screenshot"},
        ],
    }
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("report.json", json.dumps(report))
        zf.writestr("stray_root_file.dat", b"oops")
    return buf.getvalue(), False, "invalid: many simultaneous issues (15+ errors)", None


def bundle_invalid_deep_attachment_errors():
    """Attachment errors buried inside nested stages and logs."""
    report = _minimal_report(stages=[{
        "name": "Stage",
        "status": "success",
        "startTime": _ts(),
        "endTime": _ts(minutes=3),
        "attachments": [{"path": "attachments/stage_missing.bin"}],
        "steps": [{
            "name": "Step",
            "status": "success",
            "startTime": _ts(),
            "endTime": _ts(minutes=2),
            "attachments": [{"path": "wrong_dir/file.txt"}],
            "logs": [{
                "time": _ts(),
                "severity": "error",
                "message": "Captured crash",
                "attachments": [{"path": "attachments/crash.log"}],
            }],
            "steps": [{
                "name": "Action",
                "status": "success",
                "startTime": _ts(),
                "endTime": _ts(minutes=1),
                "attachments": [{"path": "attachments\\win_path.txt"}],
            }],
        }],
    }])
    return _make_bundle(report), False, "invalid: attachment errors at every nesting level", None
