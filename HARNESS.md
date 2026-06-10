# Conformance Harness

Every DiagBundle SDK MUST run these vectors in its own test suite for the spec version in `VERSION`.

## What a conformance runner must verify

1. **Valid vectors (`vectors/valid/`)** — each directory holds an input description and an
   `expected.report.json`. The SDK builds the same report and MUST produce a `report.json` that
   is **canonically equal** (see Canonicalization) to `expected.report.json`.
2. **Invalid vectors (`vectors/invalid/`)** — each holds a malformed `report.json` (or bundle).
   The SDK's reader/validator MUST reject it with an error.

## Canonicalization

Compare parsed JSON, not bytes: object key order is ignored; numbers compared by value;
timestamps compared as instants. Attachments compared by relative path + SHA-256.

## Reference checker

`reference/validate_diagbundle.py` is the canonical Python validator. SDK CI may shell out to it
or reimplement equivalent checks. Run its tests with `pytest reference/tests`.
