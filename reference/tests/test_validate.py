"""Test suite for validate_diagbundle.py.

Discovers all ``bundle_*`` functions in fixtures.py, writes each to a temp
file, runs the validator, and checks the result matches the expected outcome.

Fixtures return a 4-tuple:
    (data, expected_valid, description, expected_errors)

- ``expected_errors is None`` — only check pass/fail (multi-issue & valid bundles).
- ``expected_errors = [substr, ...]`` — each substring must appear in exactly
  one error, and no unexpected errors may be present.

Uses only the stdlib (unittest) — no external dependencies.

Run with:
    python3 -m unittest tests.test_validate -v
    python3 tests/test_validate.py
"""

import inspect
import logging
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from tests import fixtures
from validate_diagbundle import validate

logging.getLogger("diagbundle-validator").setLevel(logging.CRITICAL + 1)


def _make_test(data: bytes, expected_valid: bool, description: str,
               expected_errors: list[str] | None):
    """Create a test method for a single fixture."""

    def test(self: unittest.TestCase):
        with tempfile.NamedTemporaryFile(suffix=".diagbundle", delete=False) as f:
            f.write(data)
            path = f.name
        try:
            ctx = validate(path)

            # 1) Always check pass/fail.
            self.assertEqual(
                ctx.ok,
                expected_valid,
                f"Expected {'VALID' if expected_valid else 'INVALID'} "
                f"but got {'VALID' if ctx.ok else 'INVALID'}"
                + (f"\nErrors: {ctx.errors}" if not expected_valid and ctx.ok else ""),
            )

            # 2) If specific errors are declared, assert on them.
            if expected_errors is not None:
                errors = list(ctx.errors)  # mutable copy
                for substr in expected_errors:
                    match = [e for e in errors if substr in e]
                    self.assertTrue(
                        match,
                        f"Expected an error containing '{substr}', "
                        f"but none found.\nActual errors: {ctx.errors}",
                    )
                    # Remove matched error so it can't satisfy another substr.
                    errors.remove(match[0])

                # No unexpected errors should remain.
                self.assertEqual(
                    errors,
                    [],
                    f"Unexpected extra errors: {errors}",
                )
        finally:
            os.unlink(path)

    test.__doc__ = description
    return test


class TestDiagBundleValidation(unittest.TestCase):
    """Dynamically generated test cases from fixtures."""
    pass


for _name, _func in sorted(inspect.getmembers(fixtures, inspect.isfunction)):
    if _name.startswith("bundle_"):
        _data, _expected, _desc, _errors = _func()
        setattr(
            TestDiagBundleValidation,
            f"test_{_name}",
            _make_test(_data, _expected, _desc, _errors),
        )


if __name__ == "__main__":
    unittest.main()
