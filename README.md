# DiagBundle Conformance

Language-agnostic test vectors that prove an SDK is byte-compatible with the DiagBundle format.

- `vectors/valid/` — build-and-compare cases
- `vectors/invalid/` — must-reject cases
- `reference/` — the reference Python validator + its tests
- `VERSION` — the spec version these vectors target
- `HARNESS.md` — what an SDK's conformance runner must do

Consume a tagged release of this repo from your SDK's CI (download the tarball — do not vendor as a submodule).
